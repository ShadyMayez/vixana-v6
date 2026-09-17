import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.brain.v5.supervisor_contracts import (
    AgentObservation, SupervisorQuestion, SupervisorWorkOrder
)
from backend.brain.v5.agent_gateway import AgentGateway
from backend.brain.v5.supervisor_working_memory import SupervisorWorkingMemory
from backend.brain.v5.real_workflow_supervisor import RealWorkflowSupervisor


class TestRealWorkflowSupervisor(unittest.TestCase):
    """Test suite for RealWorkflowSupervisor, AgentGateway, and Working Memory."""

    def setUp(self):
        self.gateway = AgentGateway()
        self.supervisor = RealWorkflowSupervisor(target_metric=0.90, gateway=self.gateway)

    def test_agent_gateway_question_dispatch(self):
        """Verify AgentGateway dispatches questions cleanly."""
        q = SupervisorQuestion(question_id="q1", recipient="stage_1", question="Is feature family X derivable?")
        res = self.gateway.dispatch_question(q)
        
        self.assertEqual(res["status"], "answered")
        self.assertIn("stage_1", res["answer"])
        self.assertEqual(len(self.gateway.trace_log), 1)

    def test_agent_gateway_work_order_dispatch(self):
        """Verify AgentGateway dispatches work orders cleanly."""
        wo = SupervisorWorkOrder(order_id="wo1", target_stage="stage_2", objective="Run ablation", hypothesis="Hypo X")
        res = self.gateway.dispatch_work_order(wo)

        self.assertEqual(res["status"], "completed")
        self.assertEqual(res["target_stage"], "stage_2")

    def test_supervisor_working_memory(self):
        """Verify 3-layer working memory recording."""
        mem = SupervisorWorkingMemory()
        mem.set_run_facts({"run_id": "run_123", "n_rows": 2781})
        obs = AgentObservation(observation_id="obs1", run_id="run_123", stage="stage_2", agent="ModelCouncil", claim="Plateau detected")
        mem.record_observation(obs)
        mem.add_long_term_lesson("les1", {"insight": "frequency encoding works for categorical x"})

        summary = mem.get_summary()
        self.assertEqual(summary["n_run_facts"], 2)
        self.assertEqual(summary["n_working_observations"], 1)
        self.assertEqual(summary["n_long_term_lessons"], 1)

    def test_supervisor_backtracking_scenario(self):
        """Verify supervisor backtracking (Stage 2 feature clue -> Stage 1 build -> Stage 2 ablation)."""
        res = self.supervisor.handle_stage2_feature_clue("Agility_Ratio")
        
        self.assertEqual(res["status"], "backtrack_executed")
        self.assertEqual(res["s1_work_order"]["status"], "completed")
        self.assertEqual(res["s2_work_order"]["status"], "completed")
        self.assertEqual(len(self.supervisor.work_orders_log), 2)


if __name__ == "__main__":
    unittest.main()
