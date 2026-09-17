import os
import sys
import unittest
import pandas as pd
import numpy as np
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.brain.v5.stage1_data_council import Stage1DataCouncil
from backend.brain.v5.research_broker import ResearchBroker


class MockBrain:
    def reset_circuit_breaker(self):
        pass

    def reason(self, system: str = "", prompt: str = "", **kwargs) -> str:
        return '{"analysis": "clean"}'


class MockResearchBroker(ResearchBroker):
    def __init__(self):
        super().__init__()
        self.call_count = 0

    def create_request(self, **kwargs):
        from backend.brain.v5.workflow_contracts import ResearchRequest, RedactedSchemaFacts
        return ResearchRequest(
            request_id="mock_req",
            stage=kwargs.get("requester_stage", "stage1"),
            requester=kwargs.get("requester_agent", "agent"),
            question=kwargs.get("question", ""),
            redacted_schema=RedactedSchemaFacts(n_rows=100, n_features=5, task_type="binary")
        )

    def request(self, req):
        self.call_count += 1
        return super().request(req)

    def query(self, req):
        self.call_count += 1
        return super().query(req)







class TestGatedWebResearch(unittest.TestCase):
    """Test suite for Complexity-Gated Dynamic Web Research."""

    def test_simple_dataset_skips_browser_agent(self):
        """Verify simple dataset with high baseline accuracy skips browser research."""
        df_simple = pd.DataFrame({
            "feature1": np.linspace(0, 100, 100),
            "target": [0]*50 + [1]*50
        })
        broker = MockResearchBroker()
        from backend.hypothesis.hypothesis_ledger import HypothesisLedger
        ledger1 = HypothesisLedger("/tmp/test_gated_s1")
        council = Stage1DataCouncil(brain=MockBrain(), ledger=ledger1, run_dir="/tmp/test_gated_s1")
        council.research_broker = broker
        council.target_metric = 0.80  # Target threshold 80%

        df_proc, h1 = council.run(df_simple, target_col="target")

        # On perfectly separable dataset, baseline score >= 0.80 -> 0 browser requests created!
        self.assertEqual(broker.call_count, 0)

    def test_hard_dataset_triggers_browser_agent(self):
        """Verify hard dataset with low baseline accuracy triggers browser research."""
        from backend.hypothesis.hypothesis_ledger import HypothesisLedger
        np.random.seed(42)
        df_hard = pd.DataFrame({
            "Weight": np.random.uniform(180, 320, 100),
            "Sprint_40yd": np.random.uniform(4.3, 5.2, 100),
            "Height": np.random.uniform(68, 78, 100),
            "Vertical_Jump": np.random.uniform(25, 40, 100),
            "Shuttle": np.random.uniform(4.0, 4.8, 100),
            "Agility_3cone": np.random.uniform(6.8, 7.8, 100),
            "target": np.random.choice([0, 1], size=100)
        })
        broker = MockResearchBroker()
        ledger2 = HypothesisLedger("/tmp/test_gated_s2")
        council = Stage1DataCouncil(brain=MockBrain(), ledger=ledger2, run_dir="/tmp/test_gated_s2")
        council.research_broker = broker
        council.target_metric = 0.90  # High target threshold 90%

        df_proc, h1 = council.run(df_hard, target_col="target")

        # On noisy random dataset, baseline score < 0.90 -> Browser request IS created!
        self.assertGreater(broker.call_count, 0)



if __name__ == "__main__":
    unittest.main()
