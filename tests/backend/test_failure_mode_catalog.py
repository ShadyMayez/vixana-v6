from backend.awareness.failure_mode_catalog import FailureModeCatalog


def test_failure_mode_catalog_classifies_stage3_without_gate() -> None:
    catalog = FailureModeCatalog()
    decisions = catalog.classify(
        {
            "task_type": "classification",
            "current_anchor": {"is_strong_anchor": False, "anchor_validation_strategy": "holdout"},
            "weakness_profile": {"stage3_candidate_needed": False},
            "stage3_evidence": {"requested": True, "gate_unlocked": False},
            "dataset_personality": {"high_cardinality_level": "low", "imbalance_level": "low"},
            "budget_state": {"cost_pressure": "low"},
        }
    )
    assert any(item.failure_mode == "stage3_without_gate" for item in decisions)


def test_failure_mode_catalog_classifies_budget_waste() -> None:
    catalog = FailureModeCatalog()
    decisions = catalog.classify(
        {
            "task_type": "classification",
            "current_anchor": {"is_strong_anchor": True, "anchor_validation_strategy": "holdout"},
            "weakness_profile": {},
            "stage3_evidence": {},
            "dataset_personality": {"high_cardinality_level": "low", "imbalance_level": "low"},
            "budget_state": {"cost_pressure": "high"},
        }
    )
    assert any(item.failure_mode == "budget_waste" for item in decisions)
