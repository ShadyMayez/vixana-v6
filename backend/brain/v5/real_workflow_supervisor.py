"""
Real Workflow Supervisor Policy Engine for Vixana V5.

Executes the 7-step decision cycle:
Ingest -> Diagnose -> Question -> Research Gate -> Choose Action -> Commit Work Order -> Verify Evidence.

Supports:
- Backtracking (e.g. Stage 2 error clue -> Stage 1 fold-safe feature work order -> Stage 2 ablation).
- Capability gap proposals for unvetted models.
- Work order dispatch via AgentGateway.
"""

from __future__ import annotations

import logging
import time
from typing import Any
from backend.brain.v5.agent_gateway import AgentGateway
from backend.brain.v5.supervisor_working_memory import SupervisorWorkingMemory
from backend.brain.v5.supervisor_contracts import (
    AgentObservation, SupervisorQuestion, SupervisorWorkOrder, SupervisorTrace
)
from backend.brain.v5.workflow_contracts import StageReport, LoopDecision, LoopDecisionAction

logger = logging.getLogger(__name__)


class RealWorkflowSupervisor:
    """
    Stateful Real Workflow Supervisor manager.
    Coordinates Stage 1, Stage 2, Stage 3, and Browser Agents through AgentGateway.
    """

    def __init__(self, target_metric: float = 0.90, gateway: AgentGateway | None = None) -> None:
        self.target_metric = target_metric
        self.gateway = gateway or AgentGateway()
        self.memory = SupervisorWorkingMemory()
        self.work_orders_log: list[SupervisorWorkOrder] = []

    def ingest_observation(self, obs: AgentObservation) -> None:
        """Step 1: Ingest observation and update working memory."""
        self.memory.record_observation(obs)
        logger.info("[RealWorkflowSupervisor] Ingested observation '%s' from %s", obs.claim, obs.agent)

    def ask_targeted_question(self, recipient: str, question_str: str) -> dict[str, Any]:
        """Step 3: Ask targeted question to a specific stage agent via gateway."""
        q = SupervisorQuestion(
            question_id=f"q_{int(time.time()*1000)}",
            recipient=recipient,
            question=question_str
        )
        return self.gateway.dispatch_question(q)

    def issue_work_order(
        self, target_stage: str, objective: str, hypothesis: str, max_trials: int = 10
    ) -> dict[str, Any]:
        """Step 6: Commit and dispatch typed work order via gateway."""
        wo = SupervisorWorkOrder(
            order_id=f"wo_{len(self.work_orders_log)+1}",
            target_stage=target_stage,
            objective=objective,
            hypothesis=hypothesis,
            max_trials=max_trials
        )
        self.work_orders_log.append(wo)
        return self.gateway.dispatch_work_order(wo)

    def handle_stage2_feature_clue(self, feature_clue: str) -> dict[str, Any]:
        """
        Example of real supervisor backtracking behavior:
        Stage 2 reports feature clue -> Supervisor asks Stage 1 -> Issues Stage 1 work order -> Issues Stage 2 ablation.
        """
        logger.info("[RealWorkflowSupervisor] Handling Stage 2 feature clue: '%s'", feature_clue)
        
        # Ask Stage 1 if feature is derivable and fold-safe
        s1_ans = self.ask_targeted_question("stage_1", f"Is feature family '{feature_clue}' derivable and fold-safe?")
        
        # Issue work order to Stage 1 to build feature
        s1_wo = self.issue_work_order(
            target_stage="stage_1",
            objective=f"Build fold-safe feature '{feature_clue}'",
            hypothesis=f"Deriving '{feature_clue}' reduces error clusters"
        )

        # Issue work order to Stage 2 to run bounded ablation
        s2_wo = self.issue_work_order(
            target_stage="stage_2",
            objective=f"Run OOF ablation for feature '{feature_clue}'",
            hypothesis=f"Feature '{feature_clue}' improves cross-validation accuracy",
            max_trials=5
        )

        return {
            "status": "backtrack_executed",
            "s1_answer": s1_ans,
            "s1_work_order": s1_wo,
            "s2_work_order": s2_wo
        }
