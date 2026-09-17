import pytest
from backend.brain.v5.plan_schema import PlanSchemaV2
from backend.hypothesis.hypothesis import DataHypothesis
from backend.brain.v5.stage1_data_council import SherlockLeadAgent

def test_sanitize_raw_plan_exists_and_filters_keys():
    """Verify PlanSchemaV2.sanitize_raw_plan exists and filters raw input dict cleanly."""
    raw_input = {
        "balancing": "smote",
        "pca_components": 5,
        "invalid_key_xxx": "should_be_stripped",
        "drop_features": ["Age", "Weight"],
    }
    sanitized = PlanSchemaV2.sanitize_raw_plan(raw_input)
    assert "invalid_key_xxx" not in sanitized
    assert sanitized["balancing"] == "smote"
    assert sanitized["pca_components"] == 5
    assert sanitized["drop_features"] == ["Age", "Weight"]

def test_sherlock_synthesise_renders_and_enforces_escalation_directives():
    """Verify SherlockLeadAgent renders escalation directives and enforces drop_features compliance."""
    agent = SherlockLeadAgent(brain=None)

    # Mock speak_structured response from LLM
    agent.speak_structured = lambda briefing, **kwargs: {
        "balancing": "none",
        "pca_components": 0,
        "drop_features": [],
        "summary": briefing,
    }

    # Create H2 hypothesis with recommended_data_fix
    h2 = DataHypothesis(
        hypothesis_id="h2_test",
        iteration=2,
        created_by="stage2_iter1",
        failure_analysis={
            "summary": "High overfitting on raw features Age and Weight",
            "suspected_cause": "Noisy features",
            "recommended_data_fix": {
                "action": "drop_features",
                "params": ["Age", "Sprint_40yd", "Weight"],
            },
            "recommended_model_direction": {
                "action": "use_class_weight",
            },
        },
    )

    all_proposals = {
        "balance": {"proposal": "none"},
        "feature": {"proposal": "none"},
    }

    res = agent.synthesise(all_proposals, incoming_hypothesis=h2, n_features=10, n_samples=500)

    # Verify that drop_features was post-enforced and contains all recommended features
    assert "drop_features" in res
    assert set(res["drop_features"]) == {"Age", "Sprint_40yd", "Weight"}
