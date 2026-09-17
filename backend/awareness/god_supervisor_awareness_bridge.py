from __future__ import annotations

from typing import Any, Mapping

from .schemas import GodSupervisorAwarenessBrief, TaskAwarenessReport


class GodSupervisorAwarenessBridge:
    def build_brief(
        self,
        awareness_report: TaskAwarenessReport,
        runtime_context: Mapping[str, Any],
    ) -> GodSupervisorAwarenessBrief:
        decision = awareness_report.decision
        context = awareness_report.context
        traffic_requirements = []
        if decision.stage3_gate_recommended:
            traffic_requirements.extend(["evaluated_candidates>=3", "plateau_evidence", "traffic_controller_approval"])
        if decision.stop_recommended:
            traffic_requirements.append("keeper_state_exists")
        missing_evidence = []
        if decision.threshold_tuning_required and not context.threshold_optimization:
            missing_evidence.append("threshold_optimization")
        if decision.calibration_required and not context.calibration_summary:
            missing_evidence.append("calibration_summary")
        return GodSupervisorAwarenessBrief(
            run_id=context.run_id,
            stage=context.stage,
            governor_decision=decision.decision,
            strategy_mode=decision.strategy_mode,
            current_anchor_state=context.current_anchor.to_dict(),
            dataset_personality=context.dataset_personality.to_dict(),
            primary_weakness=context.weakness_profile.primary_weakness,
            recommended_next_action=decision.next_best_action,
            blocked_actions=list(decision.blocked_actions),
            top_skill_hypotheses=list(awareness_report.skill_recommendations[:5]),
            stage3_recommendation={
                "recommended": bool(decision.stage3_gate_recommended),
                "decision": decision.decision,
            },
            traffic_requirements=traffic_requirements,
            missing_evidence=missing_evidence,
        )


def build_god_supervisor_awareness_brief(
    awareness_report: TaskAwarenessReport,
    runtime_context: Mapping[str, Any],
) -> GodSupervisorAwarenessBrief:
    return GodSupervisorAwarenessBridge().build_brief(awareness_report, runtime_context)
