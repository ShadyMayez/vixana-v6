from backend.awareness.god_supervisor_awareness_bridge import build_god_supervisor_awareness_brief
from backend.awareness.schemas import (
    BudgetAwarenessState,
    CurrentAnchorState,
    DatasetPersonality,
    RunWeaknessProfile,
    TaskAwarenessContext,
    TaskAwarenessDecision,
    TaskAwarenessReport,
)


def test_bridge_is_advisory_and_preserves_keeper_authority() -> None:
    context = TaskAwarenessContext(
        run_id="run1",
        stage="stage_2_modeling",
        task_type="classification",
        target_metric="weighted_f1",
        current_anchor=CurrentAnchorState(anchor_model_family="logistic_regression", anchor_model_name="LogisticRegression", is_strong_anchor=True),
        dataset_personality=DatasetPersonality(task_type="classification"),
        weakness_profile=RunWeaknessProfile(primary_weakness="threshold_tuning_missing", threshold_tuning_needed=True),
        budget_state=BudgetAwarenessState(budget_level="medium"),
    )
    decision = TaskAwarenessDecision(
        run_id="run1",
        stage="stage_2_modeling",
        decision="tune_threshold",
        strategy_mode="calibration_first",
        current_anchor_action="exploit_anchor",
        next_best_action="tune_threshold",
        complexity_level_allowed="low",
        model_breadth_allowed="narrow",
        threshold_tuning_required=True,
        calibration_required=False,
        feature_expansion_allowed=False,
        search_allowed=False,
        stage3_gate_recommended=False,
        stop_recommended=False,
    )
    report = TaskAwarenessReport(context=context, decision=decision)
    brief = build_god_supervisor_awareness_brief(report, {})
    assert brief.recommended_next_action == "tune_threshold"
    assert brief.keeper_safety["promotion_rule"] == "BestModelKeeper only"
