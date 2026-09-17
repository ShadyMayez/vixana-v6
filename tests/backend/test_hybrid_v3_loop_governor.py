from backend.runtime.hybrid_v3_loop_governor import HybridV3LoopGovernor


def test_loop_governor_stops_repeated_action_signature():
    decision = HybridV3LoopGovernor().evaluate(
        {
            "run_id": "run_loop",
            "best_score": 0.7,
            "target_score": 0.9,
            "budget_remaining": 60,
            "candidate_count": 3,
            "action_signature": "abc",
            "repeated_action_signatures": ["abc"],
        }
    )

    assert decision.decision == "stop_repeated_action"
    assert decision.allowed is False


def test_loop_governor_warns_on_evidence_free_agent_claim():
    decision = HybridV3LoopGovernor().evaluate(
        {
            "run_id": "run_loop",
            "best_score": 0.7,
            "target_score": 0.9,
            "budget_remaining": 60,
            "candidate_count": 1,
            "agent_proposals": [{"claim": "jump to stage 3", "recommended_action": "enter_stage3"}],
        }
    )

    assert any("cannot unlock loops" in warning for warning in decision.warnings)
    assert decision.decision != "enter_stage3"


def test_loop_governor_requires_more_evidence_for_stage3_gate_without_plateau():
    decision = HybridV3LoopGovernor().evaluate(
        {
            "run_id": "run_loop",
            "best_score": 0.78,
            "previous_best_score": 0.7798,
            "target_score": 0.9,
            "budget_remaining": 60,
            "candidate_count": 1,
            "stage3_gate_requested_without_evidence": True,
            "team_consensus": {"recommended_next_action": "request_stage3_gate"},
        }
    )

    assert decision.decision == "request_more_evidence"
    assert "plateau_evidence" in decision.required_evidence


def test_loop_governor_requests_stage3_gate_when_hpo_is_exhausted_and_plateaued():
    decision = HybridV3LoopGovernor().evaluate(
        {
            "run_id": "run_loop",
            "best_score": 0.79,
            "previous_best_score": 0.7899,
            "target_score": 0.9,
            "budget_remaining": 60,
            "candidate_count": 4,
            "prepared_data_contract_exists": True,
            "keeper_state_exists": True,
            "plateau_streak": 2,
            "hpo_exhausted": True,
        }
    )

    assert decision.decision == "request_stage3_gate"
    assert decision.allowed is True
