"""
Vixana Brain V2 pipeline supervisor.

This module provides a deterministic advisory supervisor for the future
three-stage Brain V2 runtime:

1. Stage 1 Data Reasoning
2. Stage 2 Modeling Lab
3. Stage 3 Advanced Lab
4. Evaluation
5. Export

The supervisor controls direction, not outcomes.

It must never:
- train models
- promote models
- export models
- mutate BestModelKeeper
- overwrite best_score directly
- overwrite best_model_name directly
- hide lower-scoring candidates
- execute search without redaction
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional
from uuid import uuid4

from backend.brain.messages import StageName, to_json_safe
from backend.brain.state import (
    BrainV2State,
    RuntimeDecision,
    StageGateState,
    SupervisorDecisionRecord,
    validate_brain_state,
)


JsonDict = Dict[str, Any]


@dataclass(frozen=True)
class SupervisorConfig:
    """Configuration for deterministic supervisor decisions."""

    min_stage_3_candidates: int = 3
    min_stage_3_families: int = 3
    stage_2_loop_threshold_for_stuck: int = 2
    stage_1_loop_threshold_for_stuck: int = 1
    close_score_gap_threshold: float = 0.03
    critical_leakage_levels: List[str] = field(
        default_factory=lambda: ["high", "critical"]
    )
    disabled_branches: List[str] = field(
        default_factory=lambda: ["text", "image", "multimodal", "time_series"]
    )


@dataclass(frozen=True)
class SupervisorDecision:
    """
    Internal decision object before converting to SupervisorDecisionRecord.

    This is advisory only.
    """

    decision: RuntimeDecision
    confidence: float
    reason: str
    transition_from: StageName
    transition_to: StageName
    transition_reason: str
    stage_3_gate: StageGateState
    blocked_actions: List[JsonDict] = field(default_factory=list)
    next_action_plan: List[JsonDict] = field(default_factory=list)
    evidence_ids: List[str] = field(default_factory=list)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


class PipelineSupervisor:
    """
    Deterministic advisory supervisor for Brain V2 stage transitions.

    The supervisor reads BrainV2State evidence and returns a
    SupervisorDecisionRecord. It does not execute the decision.
    """

    def __init__(self, config: Optional[SupervisorConfig] = None) -> None:
        self.config = config or SupervisorConfig()

    def decide(self, state: BrainV2State | Mapping[str, Any]) -> SupervisorDecisionRecord | JsonDict:
        """
        Decide the next high-level runtime direction.

        This method validates state, computes Stage 3 gate evidence, creates an
        advisory decision, and returns a persistable SupervisorDecisionRecord.
        """

        if isinstance(state, Mapping):
            return self._decide_from_legacy_evidence(state)

        validate_brain_state(state)
        gate = self.compute_stage_3_gate(state)

        decision = self._decide_from_state(state=state, gate=gate)
        return self._to_record(state=state, decision=decision)

    def _decide_from_legacy_evidence(self, evidence: Mapping[str, Any]) -> JsonDict:
        """Compatibility path for existing controller/Stage 3 dict callers."""

        target_score = float(evidence.get("target_score", 0.9) or 0.9)
        best_score = float(evidence.get("best_score", 0.0) or 0.0)
        candidate_results = list(evidence.get("candidate_results", []) or [])
        recovery_actions = list(evidence.get("recovery_actions", []) or [])
        trained_count = int(evidence.get("trained_count", len(candidate_results)) or 0)
        stage_1_loop_count = int(evidence.get("stage_1_loop_count", 0) or 0)
        stage_2_loop_count = int(evidence.get("stage_2_loop_count", 0) or 0)
        explicit_stuck = bool(evidence.get("explicit_stuck", False))
        advanced_recovery_ran = bool(evidence.get("advanced_recovery_ran", False))
        stage = str(evidence.get("stage", ""))
        search_enabled = bool(evidence.get("search_enabled", False))
        search_status = str(evidence.get("search_status", ""))
        cycle_evidence = dict(evidence.get("cycle_evidence", {}) or {})
        remaining_candidate_estimate = int(evidence.get("remaining_candidate_estimate", cycle_evidence.get("remaining_candidate_estimate", 0)) or 0)

        scores = [float(item.get("score", 0.0) or 0.0) for item in candidate_results if isinstance(item, Mapping)]
        recent = scores[-3:]
        recent_improvement = max(recent) - min(recent) if len(recent) >= 2 else 0.0
        families = {
            str(item.get("model_name", ""))
            for item in candidate_results
            if isinstance(item, Mapping) and item.get("model_name")
        }
        below_target = best_score < target_score
        plateau = bool(cycle_evidence.get("plateau", False) or (len(recent) >= 3 and recent_improvement < 0.005))
        clustered_below_target = bool(cycle_evidence.get("clustered_below_target", False))
        cycle_stuck_signals = list(cycle_evidence.get("stuck_signals", []) or [])
        strong_stuck_signals = {
            "recent_best_improvement<0.005",
            "candidate_scores_clustered_below_target",
            "duplicate_candidates_skipped",
            "no_remaining_candidate_lift",
            "zero_improvement_this_cycle",
            "single_candidate_no_lift",
            "all_candidates_below_60pct",
        }
        has_strong_stuck_signal = any(str(signal) in strong_stuck_signals for signal in cycle_stuck_signals)
        has_stuck_evidence = bool(plateau or clustered_below_target or explicit_stuck or has_strong_stuck_signal)
        strong_stuck_count = sum(1 for s in cycle_stuck_signals if str(s) in strong_stuck_signals)

        base = {
            "target_score": target_score,
            "best_score": best_score,
            "score_gap": max(0.0, target_score - best_score),
            "trained_count": trained_count,
            "family_count": len(families),
            "recent_improvement": recent_improvement,
            "plateau": plateau,
            "clustered_below_target": clustered_below_target,
            "cycle_stuck_signals": cycle_stuck_signals,
            "strong_stage_2_stuck_evidence": has_stuck_evidence,
            "remaining_candidate_estimate": remaining_candidate_estimate,
            "stage_1_loop_count": stage_1_loop_count,
            "stage_2_loop_count": stage_2_loop_count,
            "advanced_recovery_ran": advanced_recovery_ran,
        }
        # 1. Target met — stop immediately
        if not below_target:
            return {
                **base,
                "decision": "stop_target_met",
                "reason": "Best validated score meets or exceeds the target.",
                "next_action": "export_keeper_model",
            }
        # 2. Already inside Stage 3 — continue search if enabled
        if stage == "stage_3_advanced_lab" and search_enabled and search_status not in {"completed", "blocked_by_privacy_guard"}:
            return {
                **base,
                "decision": "run_search",
                "reason": "Stage 3 is active, target is still unmet, and search is explicitly enabled.",
                "next_action": "run_search",
            }
        # 3. Not enough candidates yet — keep training in Stage 2
        if trained_count < self.config.min_stage_3_candidates:
            return {
                **base,
                "decision": "continue_stage_2",
                "reason": "Fewer than three validated candidates exist, so advanced escalation is premature.",
                "next_action": "train_more_classical_candidates",
            }
        # 4. ENTER STAGE 3: strong stuck evidence + loopback done
        #    (This MUST come before the loop_to_stage_1 check to avoid the catch-22)
        if has_stuck_evidence and stage_1_loop_count >= 1:
            return {
                **base,
                "decision": "enter_stage_3",
                "reason": "Below target with strong stuck evidence after loopback or family diversity; Stage 3 Advanced Lab is unlocked.",
                "next_action": "run_advanced_lab",
            }
        # 5. ENTER STAGE 3: 2+ strong stuck signals even without loopback (pipeline is clearly stuck)
        if has_stuck_evidence and strong_stuck_count >= 2:
            return {
                **base,
                "decision": "enter_stage_3",
                "reason": "Multiple strong stuck signals detected; escalating to Stage 3 Advanced Lab without requiring loopback.",
                "next_action": "run_advanced_lab",
            }
        # 6. Advanced recovery already ran (Stage 3 re-entry for search)
        if advanced_recovery_ran:
            return {
                **base,
                "decision": "enter_stage_3",
                "reason": "Advanced recovery evidence exists; Stage 3 compared NN/ensemble/search options against the keeper.",
                "next_action": "keep_best_model_or_continue_search",
            }
        # 7. Stuck but no loopback yet — loop back to Stage 1 for feature enrichment
        max_loops = int(evidence.get("max_stage_1_loops", 3) or 3)
        if below_target and has_stuck_evidence and stage_1_loop_count < max_loops:
            return {
                **base,
                "decision": "loop_to_stage_1",
                "reason": f"Stage 2 plateaued below target (loop {stage_1_loop_count + 1}/{max_loops}); returning to Stage 1 with candidate failure evidence.",
                "next_action": "refresh_feature_strategy_with_failure_context",
            }
        # 8. No stuck evidence yet and candidates remain — continue Stage 2
        if below_target and not has_stuck_evidence and remaining_candidate_estimate > 0:
            return {
                **base,
                "decision": "continue_stage_2",
                "reason": "Target is not met, but Stage 2 still has untried candidates and no strong plateau/stuck evidence yet.",
                "next_action": "train_next_classical_batch",
            }
        # 9. Loopback done but candidates remain and no stuck — keep modeling
        if below_target and stage_1_loop_count >= 1 and remaining_candidate_estimate > 0 and not has_stuck_evidence:
            return {
                **base,
                "decision": "continue_stage_2",
                "reason": "Stage 1 loopback happened, but Stage 2 still has untried candidates and no strong stuck evidence; keep modeling before Stage 3.",
                "next_action": "train_next_classical_batch",
            }
        # 10. Fallback: stuck with exhausted loops — escalate to Stage 3
        if has_stuck_evidence:
            return {
                **base,
                "decision": "enter_stage_3",
                "reason": "All loopback attempts exhausted with persistent stuck evidence; escalating to Stage 3.",
                "next_action": "run_advanced_lab",
            }
        return {
            **base,
            "decision": "loop_to_stage_1",
            "reason": "Below target with insufficient evidence; returning to data reasoning for deeper analysis.",
            "next_action": "refresh_kb_and_tool_strategy",
        }

    def compute_stage_3_gate(self, state: BrainV2State) -> StageGateState:
        """
        Compute Stage 3 gate without mutating BrainV2State.

        Stage 3 unlock requires:
        - evaluated_candidates >= min_stage_3_candidates
        - best_score < target_score
        - stuck signal exists
        """

        enough_candidates = state.evaluated_candidates >= self.config.min_stage_3_candidates

        below_target = (
            state.best_score is not None
            and state.target_score is not None
            and float(state.best_score) < float(state.target_score)
        )

        stuck_signals: List[str] = []

        if state.plateau_detected:
            stuck_signals.append("plateau_detected")

        if state.families_tried_count >= self.config.min_stage_3_families:
            stuck_signals.append("families_tried_count>=3")

        if state.stage_2_loop_count >= self.config.stage_2_loop_threshold_for_stuck:
            stuck_signals.append("stage_2_loop_count>=2")

        if state.stage_1_loop_count >= self.config.stage_1_loop_threshold_for_stuck:
            stuck_signals.append("stage_1_loop_count>=1")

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

        return StageGateState(
            checked=True,
            unlocked=unlocked,
            locked_reason=locked_reason,
            transition_reason="stage_3_gate_satisfied" if unlocked else None,
            enough_candidates=enough_candidates,
            below_target=bool(below_target),
            stuck_signal=stuck_signal,
            stuck_signals=stuck_signals,
        )

    def _decide_from_state(
        self,
        *,
        state: BrainV2State,
        gate: StageGateState,
    ) -> SupervisorDecision:
        """Main deterministic decision tree."""

        if self._data_is_invalid(state):
            return self._decision(
                state=state,
                gate=gate,
                decision=RuntimeDecision.STOP_DATA_INVALID,
                confidence=0.95,
                reason="Target/data state is invalid or critical leakage risk is unresolved.",
                to_stage=state.current_stage,
                transition_reason="data_invalid",
                blocked_actions=[
                    self._blocked_action(
                        action="continue_modeling",
                        reason="Data or target is invalid. Modeling must not continue until repaired.",
                        required_evidence_to_unblock=[
                            "target_valid=true",
                            "leakage_risk not high/critical",
                            "validation can be trusted",
                        ],
                        risk_flags=["data_invalid"],
                    )
                ],
                next_action_plan=[
                    self._next_action(
                        action="repair_target_or_data_quality",
                        stage=StageName.STAGE_1_DATA_REASONING,
                        why="Invalid target/data must be repaired before modeling.",
                        expected_cost="medium",
                        required_tools=[
                            "TargetSemanticsRepairTool",
                            "LeakageInvestigatorTool",
                        ],
                    )
                ],
            )

        if self._target_met_safely(state):
            return self._decision(
                state=state,
                gate=gate,
                decision=RuntimeDecision.STOP_TARGET_MET,
                confidence=0.96,
                reason="Target score is met with reliable validation evidence.",
                to_stage=StageName.EVALUATION,
                transition_reason="target_met",
                blocked_actions=[],
                next_action_plan=[
                    self._next_action(
                        action="final_evaluation_and_keeper_export",
                        stage=StageName.EVALUATION,
                        why="BestModelKeeper should provide final accepted model and export source.",
                        expected_cost="low",
                        required_tools=["ModelComparisonReporterTool"],
                    )
                ],
            )

        if not state.validation_reliable and state.current_stage != StageName.STAGE_1_DATA_REASONING:
            return self._decision(
                state=state,
                gate=gate,
                decision=RuntimeDecision.LOOP_TO_STAGE_1,
                confidence=0.88,
                reason="Validation is not reliable. Loop back to Data Reasoning before trusting scores.",
                to_stage=StageName.STAGE_1_DATA_REASONING,
                transition_reason="validation_unreliable",
                blocked_actions=[
                    self._blocked_action(
                        action="enter_stage_3",
                        reason="Stage 3 cannot run while validation is unreliable.",
                        required_evidence_to_unblock=[
                            "validation_reliable=true",
                            "evaluated_candidates>=3",
                            "below_target=true",
                            "stuck_signal=true",
                        ],
                        risk_flags=["validation_unreliable"],
                    )
                ],
                next_action_plan=[
                    self._next_action(
                        action="repair_validation_strategy",
                        stage=StageName.STAGE_1_DATA_REASONING,
                        why="Validation warnings must be resolved before comparing candidates.",
                        expected_cost="medium",
                        required_tools=["ValidationStrategyTool"],
                    )
                ],
            )

        if state.current_stage == StageName.STAGE_1_DATA_REASONING:
            return self._decide_from_stage_1(state=state, gate=gate)

        if state.current_stage == StageName.STAGE_2_MODELING:
            return self._decide_from_stage_2(state=state, gate=gate)

        if state.current_stage == StageName.STAGE_3_ADVANCED_LAB:
            return self._decide_from_stage_3(state=state, gate=gate)

        if state.current_stage in {StageName.EVALUATION, StageName.EXPORT}:
            return self._decision(
                state=state,
                gate=gate,
                decision=RuntimeDecision.STOP_NO_SAFE_ACTION,
                confidence=0.75,
                reason="Runtime is already in evaluation/export stage and no further advisory action is required.",
                to_stage=state.current_stage,
                transition_reason="already_terminal_stage",
                blocked_actions=[],
                next_action_plan=[],
            )

        return self._decision(
            state=state,
            gate=gate,
            decision=RuntimeDecision.REQUEST_MORE_EVIDENCE,
            confidence=0.5,
            reason="Supervisor cannot determine a safe next action from current state.",
            to_stage=state.current_stage,
            transition_reason="missing_evidence",
            blocked_actions=[],
            next_action_plan=[],
        )

    def _decide_from_stage_1(
        self,
        *,
        state: BrainV2State,
        gate: StageGateState,
    ) -> SupervisorDecision:
        """Decide next action while in Stage 1."""

        if self._stage_1_handoff_ready(state):
            return self._decision(
                state=state,
                gate=gate,
                decision=RuntimeDecision.CONTINUE_STAGE_2,
                confidence=0.84,
                reason="Stage 1 evidence looks sufficient for classical/tabular modeling.",
                to_stage=StageName.STAGE_2_MODELING,
                transition_reason="stage_1_handoff_ready",
                blocked_actions=[
                    self._blocked_action(
                        action="enter_stage_3",
                        reason="Stage 1 cannot transition directly to Stage 3.",
                        required_evidence_to_unblock=[
                            "Stage 2 must evaluate enough candidates first.",
                        ],
                        risk_flags=["forbidden_transition"],
                    )
                ],
                next_action_plan=[
                    self._next_action(
                        action="start_stage_2_modeling_lab",
                        stage=StageName.STAGE_2_MODELING,
                        why="Target/profile evidence is ready for classical candidate testing.",
                        expected_cost="medium",
                        required_tools=[
                            "ValidationStrategyTool",
                            "ClassicalPortfolioTool",
                        ],
                    )
                ],
            )

        return self._decision(
            state=state,
            gate=gate,
            decision=RuntimeDecision.CONTINUE_STAGE_1,
            confidence=0.78,
            reason="Stage 1 needs more data reasoning before modeling.",
            to_stage=StageName.STAGE_1_DATA_REASONING,
            transition_reason="stage_1_incomplete",
            blocked_actions=[
                self._blocked_action(
                    action="start_modeling",
                    reason="Target/profile evidence is not ready for Stage 2.",
                    required_evidence_to_unblock=[
                        "target_valid=true",
                        "task_type known",
                        "leakage risk checked",
                        "Stage 1 handoff ready",
                    ],
                    risk_flags=["stage_1_incomplete"],
                )
            ],
            next_action_plan=[
                self._next_action(
                    action="complete_data_reasoning",
                    stage=StageName.STAGE_1_DATA_REASONING,
                    why="Need target semantics, data quality, leakage, domain, KB/skill/tool decisions.",
                    expected_cost="low",
                    required_tools=[
                        "TargetSemanticsRepairTool",
                        "LeakageInvestigatorTool",
                        "DatasetDomainDetectiveTool",
                    ],
                )
            ],
        )

    def _decide_from_stage_2(
        self,
        *,
        state: BrainV2State,
        gate: StageGateState,
    ) -> SupervisorDecision:
        """Decide next action while in Stage 2."""

        if gate.unlocked:
            return self._decision(
                state=state,
                gate=gate,
                decision=RuntimeDecision.ENTER_STAGE_3,
                confidence=0.86,
                reason="Target remains unmet after enough diverse/stuck Stage 2 evidence. Stage 3 gate is satisfied.",
                to_stage=StageName.STAGE_3_ADVANCED_LAB,
                transition_reason="stage_3_gate_satisfied",
                blocked_actions=[],
                next_action_plan=[
                    self._next_action(
                        action="enter_advanced_lab",
                        stage=StageName.STAGE_3_ADVANCED_LAB,
                        why="Use protected advanced actions while preserving keeper best.",
                        expected_cost="high",
                        required_tools=[
                            "Stage3GatekeeperTool",
                            "ProtectedNeuralLabTool",
                            "StrongerHPORetryTool",
                            "ModelComparisonReporterTool",
                        ],
                    )
                ],
            )

        if self._classical_modeling_still_needed(state):
            return self._decision(
                state=state,
                gate=gate,
                decision=RuntimeDecision.CONTINUE_STAGE_2,
                confidence=0.9,
                reason="Stage 3 is locked and Stage 2 still needs more classical candidate diversity.",
                to_stage=StageName.STAGE_2_MODELING,
                transition_reason="continue_classical_portfolio",
                blocked_actions=[
                    self._blocked_action(
                        action="enter_stage_3",
                        reason=f"Stage 3 locked: {gate.locked_reason or 'gate_not_satisfied'}.",
                        required_evidence_to_unblock=[
                            "evaluated_candidates>=3",
                            "best_score<target_score",
                            "plateau or 3+ families tried or repeated loops",
                        ],
                        risk_flags=["premature_advanced_lab"],
                    )
                ],
                next_action_plan=[
                    self._next_action(
                        action="continue_stage_2_classical_modeling",
                        stage=StageName.STAGE_2_MODELING,
                        why="Need more model-family diversity before advanced escalation.",
                        expected_cost="medium",
                        required_tools=[
                            "ClassicalPortfolioTool",
                            "HPOBudgetCommanderTool",
                            "ModelComparisonReporterTool",
                        ],
                    )
                ],
            )

        if self._should_request_more_hpo(state):
            return self._decision(
                state=state,
                gate=gate,
                decision=RuntimeDecision.REQUEST_MORE_HPO,
                confidence=0.78,
                reason="A close score gap suggests bounded stronger HPO may be safer than Stage 3 escalation.",
                to_stage=StageName.STAGE_2_MODELING,
                transition_reason="promising_gap_more_hpo",
                blocked_actions=[
                    self._blocked_action(
                        action="enter_stage_3",
                        reason=f"Stage 3 locked: {gate.locked_reason or 'gate_not_satisfied'}.",
                        required_evidence_to_unblock=[
                            "stuck signal plus enough candidate evidence",
                        ],
                        risk_flags=["premature_advanced_lab"],
                    )
                ],
                next_action_plan=[
                    self._next_action(
                        action="run_bounded_hpo_retry",
                        stage=StageName.STAGE_2_MODELING,
                        why="Promising family may improve with valid bounded HPO.",
                        expected_cost="medium",
                        required_tools=["HPOBudgetCommanderTool"],
                    )
                ],
            )

        if self._budget_exhausted(state):
            return self._decision(
                state=state,
                gate=gate,
                decision=RuntimeDecision.STOP_BUDGET_EXHAUSTED,
                confidence=0.82,
                reason="Budget is exhausted and Stage 3 gate is not satisfied.",
                to_stage=StageName.EVALUATION,
                transition_reason="budget_exhausted",
                blocked_actions=[
                    self._blocked_action(
                        action="enter_stage_3",
                        reason=f"Stage 3 locked: {gate.locked_reason or 'gate_not_satisfied'}.",
                        required_evidence_to_unblock=[
                            "enough candidates",
                            "below target",
                            "stuck signal",
                        ],
                        risk_flags=["stage_3_locked"],
                    )
                ],
                next_action_plan=[
                    self._next_action(
                        action="write_honest_final_report",
                        stage=StageName.EVALUATION,
                        why="Target was not met and no safe budget remains.",
                        expected_cost="low",
                        required_tools=["ReportNarratorTool"],
                    )
                ],
            )

        return self._decision(
            state=state,
            gate=gate,
            decision=RuntimeDecision.LOOP_TO_STAGE_1,
            confidence=0.72,
            reason="Stage 2 has no obvious safe next model action; loop back to Data Reasoning for feature/data strategy review.",
            to_stage=StageName.STAGE_1_DATA_REASONING,
            transition_reason="feature_strategy_review_needed",
            blocked_actions=[],
            next_action_plan=[
                self._next_action(
                    action="revisit_feature_and_data_strategy",
                    stage=StageName.STAGE_1_DATA_REASONING,
                    why="Data/feature hypotheses may be stale after Stage 2 evidence.",
                    expected_cost="medium",
                    required_tools=[
                        "ErrorForensicsTool",
                        "RelationshipMiningTool",
                        "FeatureAblationSelectionTool",
                    ],
                )
            ],
        )

    def _decide_from_stage_3(
        self,
        *,
        state: BrainV2State,
        gate: StageGateState,
    ) -> SupervisorDecision:
        """Decide next action while in Stage 3."""

        if not gate.unlocked:
            return self._decision(
                state=state,
                gate=gate,
                decision=RuntimeDecision.CONTINUE_STAGE_2,
                confidence=0.87,
                reason=f"Stage 3 is locked: {gate.locked_reason or 'gate_not_satisfied'}. Return to Stage 2.",
                to_stage=StageName.STAGE_2_MODELING,
                transition_reason="stage_3_locked_return_to_stage_2",
                blocked_actions=[
                    self._blocked_action(
                        action="run_advanced_lab",
                        reason="Stage 3 gate conditions are not met.",
                        required_evidence_to_unblock=[
                            "evaluated_candidates>=3",
                            "best_score<target_score",
                            "stuck_signal=true",
                        ],
                        risk_flags=["stage_3_locked"],
                    )
                ],
                next_action_plan=[
                    self._next_action(
                        action="continue_stage_2_before_advanced_lab",
                        stage=StageName.STAGE_2_MODELING,
                        why="Advanced tools require stronger below-target evidence.",
                        expected_cost="medium",
                        required_tools=["ClassicalPortfolioTool"],
                    )
                ],
            )

        if self._stage_3_budget_exhausted(state):
            return self._decision(
                state=state,
                gate=gate,
                decision=RuntimeDecision.STOP_NO_SAFE_ACTION,
                confidence=0.8,
                reason="Stage 3 is unlocked but advanced-action budget is exhausted.",
                to_stage=StageName.EVALUATION,
                transition_reason="stage_3_budget_exhausted",
                blocked_actions=[],
                next_action_plan=[
                    self._next_action(
                        action="write_honest_advanced_lab_report",
                        stage=StageName.EVALUATION,
                        why="Advanced actions were exhausted; final report must show target status honestly.",
                        expected_cost="low",
                        required_tools=[
                            "ModelComparisonReporterTool",
                            "ReportNarratorTool",
                        ],
                    )
                ],
            )

        return self._decision(
            state=state,
            gate=gate,
            decision=RuntimeDecision.ENTER_STAGE_3,
            confidence=0.8,
            reason="Stage 3 is unlocked and safe advanced actions may continue.",
            to_stage=StageName.STAGE_3_ADVANCED_LAB,
            transition_reason="continue_advanced_lab",
            blocked_actions=[],
            next_action_plan=[
                self._next_action(
                    action="run_safe_stage_3_actions",
                    stage=StageName.STAGE_3_ADVANCED_LAB,
                    why="Try protected advanced actions while preserving keeper best.",
                    expected_cost="high",
                    required_tools=[
                        "ProtectedNeuralLabTool",
                        "StrongerHPORetryTool",
                        "EnsemblePromotionPolicyTool",
                        "CalibrationUncertaintyTool",
                    ],
                )
            ],
        )

    def _data_is_invalid(self, state: BrainV2State) -> bool:
        profile = state.profile_summary

        if not profile.target_valid:
            return True

        if str(profile.task_type or "").lower() in {"invalid", "ambiguous", "unknown", ""}:
            return True

        if str(profile.leakage_risk).lower() in self.config.critical_leakage_levels:
            return True

        return False

    def _target_met_safely(self, state: BrainV2State) -> bool:
        return bool(
            state.validation_reliable
            and state.target_score is not None
            and state.best_score is not None
            and float(state.best_score) >= float(state.target_score)
        )

    def _stage_1_handoff_ready(self, state: BrainV2State) -> bool:
        profile = state.profile_summary

        if not profile.target_valid:
            return False

        if not profile.task_type or str(profile.task_type).lower() in {
            "invalid",
            "ambiguous",
            "unknown",
        }:
            return False

        if str(profile.leakage_risk).lower() in self.config.critical_leakage_levels:
            return False

        return True

    def _classical_modeling_still_needed(self, state: BrainV2State) -> bool:
        if state.evaluated_candidates < self.config.min_stage_3_candidates:
            return True

        if state.families_tried_count < self.config.min_stage_3_families:
            return True

        if not state.plateau_detected and state.stage_2_loop_count < self.config.stage_2_loop_threshold_for_stuck:
            return True

        return False

    def _should_request_more_hpo(self, state: BrainV2State) -> bool:
        if state.score_gap is None:
            return False

        if state.score_gap <= 0:
            return False

        if state.score_gap <= self.config.close_score_gap_threshold:
            return not self._budget_exhausted(state)

        return False

    def _budget_exhausted(self, state: BrainV2State) -> bool:
        return bool(
            state.budget_state.runtime_exhausted
            or state.budget_state.candidate_budget_exhausted
        )

    def _stage_3_budget_exhausted(self, state: BrainV2State) -> bool:
        return state.budget_state.stage_3_actions_used >= state.budget_state.max_stage_3_actions

    def _decision(
        self,
        *,
        state: BrainV2State,
        gate: StageGateState,
        decision: RuntimeDecision,
        confidence: float,
        reason: str,
        to_stage: StageName,
        transition_reason: str,
        blocked_actions: List[JsonDict],
        next_action_plan: List[JsonDict],
    ) -> SupervisorDecision:
        return SupervisorDecision(
            decision=decision,
            confidence=confidence,
            reason=reason,
            transition_from=state.current_stage,
            transition_to=to_stage,
            transition_reason=transition_reason,
            stage_3_gate=gate,
            blocked_actions=blocked_actions,
            next_action_plan=next_action_plan,
            evidence_ids=self._default_evidence_ids(state),
        )

    def _to_record(
        self,
        *,
        state: BrainV2State,
        decision: SupervisorDecision,
    ) -> SupervisorDecisionRecord:
        return SupervisorDecisionRecord(
            decision_id=f"supervisor_{uuid4().hex[:12]}",
            run_id=state.run_id,
            current_stage=state.current_stage,
            decision=decision.decision,
            confidence=float(decision.confidence),
            reason=decision.reason,
            transition_from=decision.transition_from,
            transition_to=decision.transition_to,
            transition_reason=decision.transition_reason,
            evidence_ids=decision.evidence_ids,
            blocked_actions=decision.blocked_actions,
            next_action_plan=decision.next_action_plan,
        )

    def _default_evidence_ids(self, state: BrainV2State) -> List[str]:
        evidence_ids = ["brain_v2_state"]

        if state.model_comparison_path:
            evidence_ids.append("model_comparison_report")

        if state.tool_decisions_path:
            evidence_ids.append("tool_decisions_report")

        if state.supervisor_decisions_path:
            evidence_ids.append("supervisor_decisions_report")

        return evidence_ids

    @staticmethod
    def _blocked_action(
        *,
        action: str,
        reason: str,
        required_evidence_to_unblock: List[str],
        risk_flags: List[str],
    ) -> JsonDict:
        return {
            "action": action,
            "reason": reason,
            "required_evidence_to_unblock": required_evidence_to_unblock,
            "risk_flags": risk_flags,
        }

    @staticmethod
    def _next_action(
        *,
        action: str,
        stage: StageName,
        why: str,
        expected_cost: str,
        required_tools: List[str],
        expected_gain: float = 0.0,
        risk_flags: Optional[List[str]] = None,
    ) -> JsonDict:
        return {
            "action": action,
            "stage": stage.value,
            "why": why,
            "expected_gain": float(expected_gain),
            "expected_cost": expected_cost,
            "risk_flags": risk_flags or [],
            "required_tools": required_tools,
            "required_artifacts": [],
            "success_condition": "Validated improvement or safer evidence is produced.",
            "stop_condition": "No validation-safe improvement or no safe budget remains.",
        }


def decide_next_stage(
    state: BrainV2State,
    config: Optional[SupervisorConfig] = None,
) -> SupervisorDecisionRecord:
    """Convenience function for advisory next-stage decisions."""

    return PipelineSupervisor(config=config).decide(state)


def supervisor_record_to_dict(record: SupervisorDecisionRecord) -> JsonDict:
    """Convert supervisor decision record to JSON-safe dictionary."""

    return to_json_safe(record)


__all__ = [
    "PipelineSupervisor",
    "SupervisorConfig",
    "SupervisorDecision",
    "decide_next_stage",
    "supervisor_record_to_dict",
]
