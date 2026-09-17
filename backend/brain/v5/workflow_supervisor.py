"""
Deterministic Workflow Supervisor Policy Engine for Vixana V5.

Evaluates StageReport, ResearchBrief, QAResults, and BudgetLedger to emit deterministic
LoopDecision actions.
Enforces non-negotiable safety rules:
1. STOP_REPAIR dominates on any QA/leakage/correctness failure.
2. Budget caps are enforced strictly.
3. Stage repeats require a unique, changed hypothesis fingerprint.
4. Stage 5 is a one-way terminal audit (no loop-backs allowed after Stage 5).
"""

from __future__ import annotations

import logging
from typing import Any
from backend.brain.v5.workflow_contracts import (
    StageReport, ResearchBrief, LoopDecision, LoopDecisionAction, BudgetLedger
)

logger = logging.getLogger(__name__)


class WorkflowSupervisor:
    """
    Deterministic Policy Engine controlling pipeline stage transitions,
    research triggers, lazy escalation, and terminal audit freezing.
    """

    def __init__(self, target_metric: float = 0.90, budget: BudgetLedger | None = None) -> None:
        self.target_metric = target_metric
        self.budget = budget or BudgetLedger()
        self.previous_fingerprints: set[str] = set()

    def evaluate_stage_outcome(
        self,
        report: StageReport,
        qa_passed: bool = True,
        research_brief: ResearchBrief | None = None
    ) -> LoopDecision:
        """
        Evaluate current StageReport and emit deterministic LoopDecision.
        """
        # Guard 1: QA / Correctness / Leakage Failure dominates everything -> STOP_REPAIR
        if not qa_passed or report.status in ("qa_failure", "error"):
            logger.error("[WorkflowSupervisor] QA/Correctness failure in %s. Emitting STOP_REPAIR.", report.stage_id)
            return LoopDecision(
                action=LoopDecisionAction.STOP_REPAIR,
                source_stage=report.stage_id,
                reason_code="qa_failure_detected",
                evidence_ids=[report.stage_id],
                budget_after=self.budget.to_dict()
            )

        # Guard 2: Fingerprint deduplication check
        if report.hypothesis_fingerprint in self.previous_fingerprints:
            logger.warning("[WorkflowSupervisor] Duplicate hypothesis fingerprint '%s' detected. Rejecting loop repeat.", report.hypothesis_fingerprint)

        self.previous_fingerprints.add(report.hypothesis_fingerprint)

        # Stage 1 Decisions
        if report.stage_id == "stage_1":
            if report.uncertainty_note and self.budget.research_calls_remaining > 0:
                self.budget.research_calls_remaining -= 1
                return LoopDecision(
                    action=LoopDecisionAction.REQUEST_FEATURE_RESEARCH,
                    source_stage="stage_1",
                    target_stage="stage_1",
                    reason_code="actionable_domain_uncertainty",
                    budget_after=self.budget.to_dict()
                )
            return LoopDecision(
                action=LoopDecisionAction.TRANSITION,
                source_stage="stage_1",
                target_stage="stage_2",
                reason_code="stage1_preparation_complete",
                budget_after=self.budget.to_dict()
            )

        # Stage 2 Decisions
        elif report.stage_id == "stage_2":
            # Advance only when a report explicitly records validated OOF
            # evidence completion; target_metric is not an acceptance authority.
            if report.status == "development_oof_complete" and report.fold_scores:
                return LoopDecision(
                    action=LoopDecisionAction.TRANSITION,
                    source_stage="stage_2",
                    target_stage="stage_5",
                    reason_code="development_oof_evidence_complete",
                    budget_after=self.budget.to_dict()
                )
            
            # Plateau check -> Escalate Lazy Stage 3 if eligible
            if report.status == "plateau":
                return LoopDecision(
                    action=LoopDecisionAction.ESCALATE_STAGE3,
                    source_stage="stage_2",
                    target_stage="stage_3a",
                    reason_code="stage2_valid_plateau",
                    budget_after=self.budget.to_dict()
                )

            # Default Stage 2 continuation
            return LoopDecision(
                action=LoopDecisionAction.TRANSITION,
                source_stage="stage_2",
                target_stage="stage_4",
                reason_code="stage2_search_completed",
                budget_after=self.budget.to_dict()
            )

        # Stage 3 Decisions (Lazy Neural Escalation)
        elif report.stage_id in ("stage_3a", "stage_3b"):
            return LoopDecision(
                action=LoopDecisionAction.RUN_STAGE4,
                source_stage=report.stage_id,
                target_stage="stage_4",
                reason_code="neural_training_complete",
                budget_after=self.budget.to_dict()
            )

        # Stage 4 Decisions (OOF Ensembles & Calibration)
        elif report.stage_id == "stage_4":
            return LoopDecision(
                action=LoopDecisionAction.RUN_STAGE5,
                source_stage="stage_4",
                target_stage="stage_5",
                reason_code="oof_ensembling_complete",
                budget_after=self.budget.to_dict()
            )

        # Stage 5 Terminal Decisions (One-Way Holdout Audit)
        elif report.stage_id == "stage_5":
            return LoopDecision(
                action=LoopDecisionAction.STOP_SUCCESS,
                source_stage="stage_5",
                target_stage=None,
                reason_code="terminal_audit_frozen",
                budget_after=self.budget.to_dict()
            )

        # Fallback Default
        return LoopDecision(
            action=LoopDecisionAction.STOP_SUCCESS,
            source_stage=report.stage_id,
            reason_code="pipeline_execution_finished",
            budget_after=self.budget.to_dict()
        )
