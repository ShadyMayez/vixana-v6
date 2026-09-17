import tempfile
from unittest.mock import MagicMock

from backend.brain.v5.stage2_model_council import S2MemoryAgent
from backend.hypothesis.hypothesis import DataHypothesis
from backend.hypothesis.hypothesis_ledger import HypothesisLedger


def test_s2_memory_recall_dual_section_empty_history():
    with tempfile.TemporaryDirectory() as tmp_dir:
        ledger = HypothesisLedger(tmp_dir)
        mock_brain = MagicMock()
        mock_brain.reason.return_value = {"analysis": "Memory response: Avoid XGBoost with default learning rate."}

        agent = S2MemoryAgent(brain=mock_brain, ledger=ledger)

        target_facts = {
            "task_type": "binary_classification",
            "n_rows": 800,
            "n_cols": 10,
            "max_feature_skew": 1.2,
            "min_class_ratio": 0.25,
        }

        recalled = agent.recall("Stage 2 briefing text", target_facts=target_facts)

        assert "Memory response:" in recalled
        mock_brain.reason.assert_called_once()
        briefing_arg = mock_brain.reason.call_args[1]["prompt"]

        assert "[CURRENT RUN RECALL]" in briefing_arg
        assert "No previous failures. First training pass." in briefing_arg
        assert "[HISTORICAL COHORT COUNTERFACTUALS]" in briefing_arg
        assert "No similar historical runs found." in briefing_arg


def test_s2_memory_recall_capped_historical_counterfactuals():
    with tempfile.TemporaryDirectory() as tmp_dir:
        ledger = HypothesisLedger(tmp_dir)
        mock_brain = MagicMock()
        mock_brain.reason.return_value = {"analysis": "Memory analysis generated."}

        agent = S2MemoryAgent(brain=mock_brain, ledger=ledger)

        target_facts = {
            "task_type": "binary_classification",
            "n_rows": 800,
            "n_cols": 10,
            "max_feature_skew": 1.2,
            "min_class_ratio": 0.25,
        }

        # Create 5 historical matching run dicts
        historical_runs = [
            {
                "data_summary": target_facts,
                "best_model": f"Model_{i}",
                "failure_mode": f"plateau_mode_{i}",
                "directive": f"Directive action {i}",
            }
            for i in range(5)
        ]

        agent.recall("Stage 2 briefing text", target_facts=target_facts, historical_runs=historical_runs)

        briefing_arg = mock_brain.reason.call_args[1]["prompt"]
        assert "[HISTORICAL COHORT COUNTERFACTUALS]" in briefing_arg

        # Verify capping at top 3 entries
        lines = [line for line in briefing_arg.split("\n") if line.startswith("- Match Score:")]
        assert len(lines) == 3
        assert "Past Best: Model_0" in briefing_arg
        assert "Past Best: Model_1" in briefing_arg
        assert "Past Best: Model_2" in briefing_arg
        assert "Past Best: Model_3" not in briefing_arg
