import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.brain.v5.workflow_contracts import (
    StageReport, ResearchRequest, ResearchBrief, LoopDecision, LoopDecisionAction, BudgetLedger, RedactedSchemaFacts
)
from backend.brain.v5.workflow_supervisor import WorkflowSupervisor
from backend.brain.v5.research_broker import ResearchBroker


class TestWorkflowSupervisorAndBroker(unittest.TestCase):
    """Test suite for WorkflowSupervisor policy engine and ResearchBroker safety gates."""

    def setUp(self):
        self.supervisor = WorkflowSupervisor(target_metric=0.90)
        self.broker = ResearchBroker()

    def test_qa_failure_triggers_stop_repair(self):
        """Verify that QA / correctness failure immediately emits STOP_REPAIR."""
        report = StageReport(stage_id="stage_2", status="qa_failure", hypothesis_fingerprint="fp1")
        decision = self.supervisor.evaluate_stage_outcome(report, qa_passed=False)
        
        self.assertEqual(decision.action, LoopDecisionAction.STOP_REPAIR)
        self.assertEqual(decision.reason_code, "qa_failure_detected")

    def test_development_oof_completion_transitions_without_confirmation(self):
        """Completed development OOF evidence advances the typed loop; it is not confirmation."""
        report = StageReport(
            stage_id="stage_2",
            status="development_oof_complete",
            val_score=0.92,
            fold_scores=[0.90, 0.94],
            hypothesis_fingerprint="fp2",
        )
        decision = self.supervisor.evaluate_stage_outcome(report, qa_passed=True)

        self.assertIsInstance(decision, LoopDecision)
        self.assertEqual(decision.action, LoopDecisionAction.TRANSITION)
        self.assertEqual(decision.target_stage, "stage_5")
        self.assertEqual(decision.reason_code, "development_oof_evidence_complete")
        self.assertNotEqual(decision.action, LoopDecisionAction.STOP_SUCCESS)

    def test_plateau_triggers_escalate_stage3(self):
        """Verify that valid plateau in Stage 2 emits ESCALATE_STAGE3."""
        report = StageReport(stage_id="stage_2", status="plateau", val_score=0.84, hypothesis_fingerprint="fp3")
        decision = self.supervisor.evaluate_stage_outcome(report, qa_passed=True)

        self.assertEqual(decision.action, LoopDecisionAction.ESCALATE_STAGE3)
        self.assertEqual(decision.reason_code, "stage2_valid_plateau")

    def test_research_broker_sanitization_refusal(self):
        """Verify that ResearchBroker rejects requests containing forbidden terms (e.g. holdout)."""
        req = ResearchRequest(
            request_id="req1",
            stage="stage_1",
            requester="FeatureEngineer",
            question="What is the holdout set distribution?",
            redacted_schema=RedactedSchemaFacts(n_rows=2781, n_features=23, task_type="binary")
        )
        brief = self.broker.query(req)
        self.assertEqual(brief.status, "blocked")

    def test_research_broker_valid_query_and_cache(self):
        """Verify that valid research requests return cited briefs and utilize caching."""
        req = ResearchRequest(
            request_id="req2",
            stage="stage_2",
            requester="ModelStrategist",
            question="What are optimal leaf-wise parameter relationships for LightGBM?",
            redacted_schema=RedactedSchemaFacts(n_rows=2781, n_features=23, task_type="binary")
        )
        brief1 = self.broker.query(req)
        self.assertEqual(brief1.status, "complete")
        self.assertGreater(len(brief1.source_urls), 0)

        # Query identical request to test cache
        brief2 = self.broker.query(req)
        self.assertEqual(brief2.status, "complete")
        self.assertEqual(brief1.source_urls, brief2.source_urls)


if __name__ == "__main__":
    unittest.main()
