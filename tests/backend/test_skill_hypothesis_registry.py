from backend.awareness.awareness_evidence import SkillEvidence
from backend.awareness.skill_hypothesis_registry import SkillHypothesisRegistry


def test_skill_belief_updates_raise_confidence_after_success() -> None:
    registry = SkillHypothesisRegistry()
    evidence = SkillEvidence(
        run_id="run1",
        stage="stage_2_modeling",
        task_type="classification",
        dataset_personality_id="classification:medium:moderate:low",
        anchor_model_family="logistic_regression",
        action_type="tune_threshold",
        agent_name="ThresholdOptimizer",
        skill_id="threshold_tuning_required_for_f1",
        metric_name="weighted_f1",
        delta=0.03,
        cost_bucket="low",
        time_bucket="fast",
        success=True,
        evidence_strength="strong",
    )
    for _ in range(3):
        registry.update_from_evidence(evidence)
    belief = registry.beliefs["threshold_tuning_required_for_f1"]
    assert belief.estimated_success_probability > 0.7
    assert belief.recommended_policy_action == "activate"


def test_skill_belief_updates_lower_after_failure() -> None:
    registry = SkillHypothesisRegistry()
    evidence = SkillEvidence(
        run_id="run1",
        stage="stage_2_modeling",
        task_type="classification",
        dataset_personality_id="classification:medium:moderate:low",
        anchor_model_family="logistic_regression",
        action_type="stage3_request",
        agent_name="EscalationAgent",
        skill_id="stage3_only_after_plateau",
        cost_bucket="high",
        time_bucket="slow",
        failure_mode="stage3_without_gate",
        success=False,
        evidence_strength="negative",
    )
    for _ in range(3):
        registry.update_from_evidence(evidence)
    belief = registry.beliefs["stage3_only_after_plateau"]
    assert belief.estimated_success_probability < 0.4
    assert belief.recommended_policy_action in {"patch", "retire"}
