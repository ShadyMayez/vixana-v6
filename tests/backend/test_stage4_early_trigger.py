"""
Tests for Stage 4 Early-Trigger Integration & Feasibility Signal Gating (Section 1).
"""

from unittest.mock import MagicMock
import pandas as pd
import pytest

from backend.brain.v5.plan_schema import PlanSchemaV2
from backend.brain.v5.stage1_data_council import Stage1DataCouncil
from backend.hypothesis.hypothesis_ledger import HypothesisLedger


def test_plan_schema_early_trigger_fields():
    """Verify PlanSchemaV2 supports request_code_escalation fields."""
    plan_dict = {
        "request_code_escalation": "true",
        "code_escalation_reason": "Complex non-linear interaction detected.",
    }

    schema = PlanSchemaV2(**plan_dict)

    assert schema.request_code_escalation is True
    assert schema.code_escalation_reason == "Complex non-linear interaction detected."


def test_feasibility_gate_approved(tmp_path):
    """Feasibility gate approves code escalation when baseline_score is low (< 0.65)."""
    mock_brain = MagicMock()
    mock_brain.reason.return_value = {
        "analysis": "Data requires custom code transformation.",
        "request_code_escalation": True,
        "code_escalation_reason": "Low baseline performance indicates tabular primitive bottleneck.",
    }

    ledger = HypothesisLedger(str(tmp_path / "ledger.json"))
    council = Stage1DataCouncil(mock_brain, ledger, str(tmp_path))

    # Low signal noisy dataset
    df = pd.DataFrame({
        "feature1": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
        "target": [0, 1, 0, 1, 1, 0, 1, 0, 0, 1],
    })

    _, h1 = council.run(df, "target")

    assert h1.data_summary.get("code_escalation_requested") is True
    assert h1.data_summary.get("code_escalation_approved") is True


def test_feasibility_gate_rejected(tmp_path):
    """Feasibility gate rejects code escalation when baseline performance is high (e.g. perfect linear relationship)."""
    mock_brain = MagicMock()
    mock_brain.reason.return_value = {
        "analysis": "Clean dataset.",
        "request_code_escalation": True,
        "code_escalation_reason": "Unnecessary escalation attempt.",
    }

    ledger = HypothesisLedger(str(tmp_path / "ledger.json"))
    council = Stage1DataCouncil(mock_brain, ledger, str(tmp_path))

    # Easily learnable dataset
    df = pd.DataFrame({
        "feature1": list(range(20)),
        "feature2": list(range(20)),
        "target": [0 if x < 10 else 1 for x in range(20)],
    })

    _, h1 = council.run(df, "target")

    assert h1.data_summary.get("code_escalation_requested") is True
    assert h1.data_summary.get("code_escalation_approved") is False
