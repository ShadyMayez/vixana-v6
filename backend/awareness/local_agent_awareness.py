from __future__ import annotations

from typing import Any

from .awareness_policy import bucket_to_penalty
from .schemas import AgentAwarenessDecision, AgentAwarenessRequest, TaskAwarenessContext


class LocalAgentAwareness:
    def evaluate_action(
        self,
        request: AgentAwarenessRequest,
        awareness_context: TaskAwarenessContext | None = None,
    ) -> AgentAwarenessDecision:
        context = awareness_context or TaskAwarenessContext(
            run_id=request.run_id,
            stage=request.proposed_stage,
            task_type="unknown",
            target_metric="unknown",
        )
        weakness = context.weakness_profile
        anchor = context.current_anchor
        proposed = request.proposed_action.lower()
        warnings: list[str] = []
        required_evidence: list[str] = []
        decision = "allow"
        allowed = True
        priority = "normal"
        redirect = ""
        reason = "Action is aligned with the current strategy."
        if request.previous_failures_summary:
            decision = "block_repeated_path"
            allowed = False
            priority = "blocked"
            reason = "This path already failed and no new evidence was provided."
        elif any(item in proposed for item in ("stage3", "neural", "ensemble")) and not weakness.stage3_candidate_needed and not (context.target_score is not None and anchor.anchor_score is not None and anchor.anchor_score < context.target_score):
            decision = "block_stage3_gate_required"
            allowed = False
            priority = "blocked"
            reason = "Stage 3 style escalation is not justified yet."
        elif any(item in proposed for item in ("polynomial", "deep_feature", "interaction")) and weakness.feature_noise_risk:
            decision = "redirect"
            priority = "low"
            redirect = "try threshold tuning or limited missingness repair first"
            reason = "Feature expansion is too risky under current overfit/noise signals."
        elif "hpo" in proposed and (weakness.threshold_tuning_needed or weakness.calibration_needed):
            decision = "allow_after_evidence"
            priority = "gated"
            required_evidence.extend(["threshold sweep result", "calibrated anchor result"])
            reason = "Expensive search should wait until anchor-first evidence is complete."
        elif bucket_to_penalty(request.estimated_cost) >= 0.45 and anchor.is_strong_anchor and not (context.target_score is not None and anchor.anchor_score is not None and anchor.anchor_score < context.target_score):
            decision = "block_budget_waste"
            allowed = False
            priority = "blocked"
            reason = "Strong anchor exists, so this cost is not justified yet."
        elif anchor.is_strong_anchor and any(item in proposed for item in ("boost", "forest", "xgboost", "lightgbm")):
            decision = "allow_low_priority"
            priority = "low"
            warnings.append("Anchor-first path remains stronger than immediate breadth expansion.")
            reason = "Allowed, but lower priority than anchor exploitation."
        return AgentAwarenessDecision(
            run_id=request.run_id,
            agent_name=request.agent_name,
            proposed_action=request.proposed_action,
            decision=decision,
            allowed=allowed,
            priority=priority,
            budget_level=context.budget_state.budget_level,
            reason=reason,
            weakness_being_fixed=weakness.primary_weakness,
            required_evidence_before_action=required_evidence,
            warnings=warnings,
            redirect_action=redirect,
            artifact_refs=list(request.evidence_refs),
        )


def run_local_agent_awareness_check(
    request: AgentAwarenessRequest,
    awareness_context: TaskAwarenessContext | None = None,
) -> AgentAwarenessDecision:
    return LocalAgentAwareness().evaluate_action(request, awareness_context=awareness_context)


def before_agent_action_awareness_check(request: AgentAwarenessRequest, awareness_context: TaskAwarenessContext | None = None) -> AgentAwarenessDecision:
    return run_local_agent_awareness_check(request, awareness_context)


def before_hypothesis_generation_awareness_check(request: AgentAwarenessRequest, awareness_context: TaskAwarenessContext | None = None) -> AgentAwarenessDecision:
    return run_local_agent_awareness_check(request, awareness_context)


def before_hpo_awareness_check(request: AgentAwarenessRequest, awareness_context: TaskAwarenessContext | None = None) -> AgentAwarenessDecision:
    return run_local_agent_awareness_check(request, awareness_context)


def before_stage_transition_awareness_check(request: AgentAwarenessRequest, awareness_context: TaskAwarenessContext | None = None) -> AgentAwarenessDecision:
    return run_local_agent_awareness_check(request, awareness_context)


def before_stage3_gate_awareness_check(request: AgentAwarenessRequest, awareness_context: TaskAwarenessContext | None = None) -> AgentAwarenessDecision:
    return run_local_agent_awareness_check(request, awareness_context)


def before_export_awareness_check(request: AgentAwarenessRequest, awareness_context: TaskAwarenessContext | None = None) -> AgentAwarenessDecision:
    return run_local_agent_awareness_check(request, awareness_context)
