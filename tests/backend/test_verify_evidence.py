import pytest
from backend.brain.v5.stage1_data_council import verify_evidence

def test_verify_evidence_numeric_string_and_rounding():
    target_facts = {
        "imbalance_ratio": 1.843989769820972,
        "n_rows": 2224,
    }
    column_facts = {
        "Height": {"missing_pct": 0.0012},
    }

    # Case 1: Exact numeric
    evidence_1 = [{"column": "dataset", "stat": "imbalance_ratio", "value": 1.843989769820972}]
    assert verify_evidence(evidence_1, target_facts, column_facts) is True

    # Case 2: String representation of float with minor rounding
    evidence_2 = [{"column": "dataset", "stat": "imbalance_ratio", "value": "1.84"}]
    assert verify_evidence(evidence_2, target_facts, column_facts) is True

    # Case 3: Dataset row count int
    evidence_3 = [{"column": "dataset", "stat": "n_rows", "value": "2224"}]
    assert verify_evidence(evidence_3, target_facts, column_facts) is True

    # Case 4: Hallucinated metric should fail
    evidence_4 = [{"column": "dataset", "stat": "imbalance_ratio", "value": "5.0"}]
    assert verify_evidence(evidence_4, target_facts, column_facts) is False
