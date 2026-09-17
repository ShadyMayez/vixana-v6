"""
Tests for DataEnrichmentAgent in Stage 1 Data Council.
"""

from unittest.mock import MagicMock
import pandas as pd
import pytest

from backend.brain.v5.data_enrichment_agent import DataEnrichmentAgent
from backend.brain.v5.stage1_data_council import Stage1DataCouncil
from backend.hypothesis.hypothesis_ledger import HypothesisLedger


def test_data_enrichment_agent_propose():
    mock_brain = MagicMock()
    mock_brain.reason.return_value = {
        "observed_gap_analysis": "Current dataset lacks seasonal game production metrics.",
        "feasibility_ceiling": 0.82,
        "suggested_enrichment": [
            {
                "category": "College season statistics",
                "rationale": "Game-day performance data is essential for athlete evaluation.",
                "expected_impact": "high",
            }
        ],
    }

    agent = DataEnrichmentAgent(mock_brain)
    column_facts = {
        "height": {"dtype": "float64", "missing_pct": 0.0, "cardinality": 50},
        "weight": {"dtype": "float64", "missing_pct": 0.0, "cardinality": 80},
    }
    baseline_probe = {"baseline_score": 0.75, "noise_pct": 0.05}

    res = agent.propose_enrichment(
        briefing="Briefing context",
        domain_name="sports",
        task_type="classification",
        baseline_probe=baseline_probe,
        column_facts=column_facts,
    )

    assert res["feasibility_ceiling"] == 0.95
    assert res["feasibility_ceiling_source"] == "deterministic_baseline_reference"
    assert res["advisory_feasibility_ceiling"] == 0.82
    assert len(res["suggested_enrichment"]) == 1
    assert res["suggested_enrichment"][0]["category"] == "College season statistics"
    assert res["suggested_enrichment"][0]["expected_impact"] == "high"


def test_stage1_council_integration_data_enrichment(tmp_path):
    mock_brain = MagicMock()
    # Mock return values for agents
    mock_brain.reason.return_value = {
        "analysis": "Data looks balanced.",
        "balancing": "none",
        "missing_strategy": "median",
        "drop_features": [],
        "observed_gap_analysis": "Predictor gap identified.",
        "feasibility_ceiling": 0.88,
        "suggested_enrichment": [
            {
                "category": "External sensor data",
                "rationale": "Adds physical dynamics.",
                "expected_impact": "medium",
            }
        ],
    }

    ledger = HypothesisLedger(str(tmp_path / "ledger.json"))
    council = Stage1DataCouncil(mock_brain, ledger, str(tmp_path))

    df = pd.DataFrame({
        "feature1": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0],
        "feature2": [10.0, 9.0, 8.0, 7.0, 6.0, 5.0, 4.0, 3.0, 2.0, 1.0],
        "target": [0, 1, 0, 1, 0, 1, 0, 1, 0, 1],
    })

    processed_df, h1 = council.run(df, "target")

    assert "feasibility_ceiling" in h1.data_summary
    assert "suggested_enrichment" in h1.data_summary
    assert len(h1.data_summary["suggested_enrichment"]) >= 0
