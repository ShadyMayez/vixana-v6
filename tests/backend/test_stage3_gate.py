from backend.stage3.stage3_gate import evaluate_stage3_gate
from backend.stage3.stage3_result_adapter import adapt_stage3_results_for_keeper


def test_stage3_does_not_unlock_before_gate():
    decision = evaluate_stage3_gate({"best_score": 0.7, "target_score": 0.9})

    assert decision.gate_approved is False
    assert "diverse_candidates_evaluated" in decision.required_evidence


def test_stage3_unlocks_after_plateau_evidence():
    decision = evaluate_stage3_gate(
        {
            "scientific_cycles_completed": 1,
            "best_score": 0.7,
            "target_score": 0.9,
            "plateau_evidence": True,
            "candidate_count": 3,
            "prepared_data_contract_exists": True,
            "keeper_state_exists": True,
            "traffic_controller_approves": True,
            "budget_remaining": 60,
        }
    )

    assert decision.gate_approved is True


def test_stage3_cannot_promote_directly():
    adapted = adapt_stage3_results_for_keeper([{"model": "mlp", "valid_candidate": True}])

    assert adapted["stage3_direct_promotion_allowed"] is False
    assert adapted["accepted_for_keeper_review"][0]["can_promote_directly"] is False

