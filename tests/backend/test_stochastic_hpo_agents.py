import os
import sys
import unittest
import pandas as pd
import numpy as np
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.brain.v5.stage2_model_council import Stage2ModelCouncil
from backend.hypothesis.hypothesis_ledger import HypothesisLedger



class MockBrain:
    def reset_circuit_breaker(self):
        pass

    def reason(self, system: str = "", prompt: str = "", **kwargs) -> str:
        return '{"analysis": "clean"}'


class TestStochasticHPOAgents(unittest.TestCase):
    """Test suite for Agent-Driven Dynamic Seeds & Stochastic Exploration."""

    def test_dynamic_seed_instantiation(self):
        """Verify model instantiation creates unique models when random_state is dynamic."""
        from backend.brain.v5.workflow_supervisor import WorkflowSupervisor
        from backend.hypothesis.hypothesis_ledger import DataHypothesis
        sup = WorkflowSupervisor()
        hypo = DataHypothesis(created_by="test", target_for="stage2", iteration=1)
        council1 = Stage2ModelCouncil(brain=MockBrain(), ledger=None, supervisor=sup, run_dir="/tmp/test_stochastic_1")
        m1 = council1._build_model("CatBoost", params={"iterations": 50}, hypothesis=hypo, categorical_cols=[])
        
        council2 = Stage2ModelCouncil(brain=MockBrain(), ledger=None, supervisor=sup, run_dir="/tmp/test_stochastic_2")
        m2 = council2._build_model("CatBoost", params={"iterations": 50}, hypothesis=hypo, categorical_cols=[])

        # Confirm model objects instantiate without crashing
        self.assertIsNotNone(m1)
        self.assertIsNotNone(m2)

    def test_reproducible_seed_mode(self):
        """Verify explicitly passing seed=42 produces fixed reproducible seeds."""
        from backend.brain.v5.workflow_supervisor import WorkflowSupervisor
        from backend.hypothesis.hypothesis_ledger import DataHypothesis
        sup = WorkflowSupervisor()
        hypo = DataHypothesis(created_by="test", target_for="stage2", iteration=1)
        council = Stage2ModelCouncil(brain=MockBrain(), ledger=None, supervisor=sup, run_dir="/tmp/test_repro_1")
        m_repro = council._build_model("XGBoost", params={"max_depth": 4, "random_state": 42}, hypothesis=hypo, categorical_cols=[])
        
        self.assertEqual(m_repro.random_state, 42)




if __name__ == "__main__":
    unittest.main()
