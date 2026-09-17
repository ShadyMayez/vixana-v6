from backend.awareness.local_agent_awareness import run_local_agent_awareness_check
from backend.awareness.schemas import (
    AgentAwarenessRequest,
    BudgetAwarenessState,
    CurrentAnchorState,
    DatasetPersonality,
    RunWeaknessProfile,
    TaskAwarenessContext,
)


def _context() -> TaskAwarenessContext:
    return TaskAwarenessContext(
        run_id="run1",
        stage="stage_2_modeling",
        task_type="classification",
        target_metric="weighted_f1",
        current_anchor=CurrentAnchorState(
            anchor_model_family="logistic_regression",
            anchor_model_name="LogisticRegression",
            anchor_score=0.846,
            is_strong_anchor=True,
        ),
        dataset_personality=DatasetPersonality(
            task_type="classification",
            high_cardinality_level="high",
            imbalance_level="high",
            overfit_risk="high",
            noise_risk="high",
        ),
        weakness_profile=RunWeaknessProfile(
            primary_weakness="threshold_tuning_missing",
            threshold_tuning_needed=True,
            calibration_needed=True,
            feature_noise_risk=True,
        ),
        budget_state=BudgetAwarenessState(budget_level="medium"),
    )


def test_local_awareness_redirects_feature_expansion_under_overfit_risk() -> None:
    request = AgentAwarenessRequest(
        run_id="run1",
        agent_name="FeatureEngineer",
        agent_role="feature_engineer",
        proposed_action="interaction_polynomial",
        proposed_stage="stage_2_modeling",
        expected_gain="medium",
        estimated_cost="medium",
    )
    decision = run_local_agent_awareness_check(request, _context())
    assert decision.decision == "redirect"


def test_local_awareness_blocks_repeated_failed_paths() -> None:
    request = AgentAwarenessRequest(
        run_id="run1",
        agent_name="EscalationAgent",
        agent_role="escalation",
        proposed_action="neural_network",
        proposed_stage="stage_2_modeling",
        expected_gain="medium",
        estimated_cost="high",
        previous_failures_summary=["neural_network"],
    )
    decision = run_local_agent_awareness_check(request, _context())
    assert decision.decision == "block_repeated_path"


def test_local_awareness_delays_expensive_search_before_anchor_calibration() -> None:
    request = AgentAwarenessRequest(
        run_id="run1",
        agent_name="HPOAgent",
        agent_role="hpo",
        proposed_action="deep_hpo",
        proposed_stage="stage_2_modeling",
        expected_gain="medium",
        estimated_cost="high",
    )
    decision = run_local_agent_awareness_check(request, _context())
    assert decision.decision == "allow_after_evidence"
