"""
Workflow Contracts for Vixana V5.

Defines typed dataclasses for StageReports, ResearchRequests, ResearchBriefs,
LoopDecisions, and BudgetLedgers used by the Workflow Supervisor and Research Broker.
"""

from __future__ import annotations

from enum import Enum
from dataclasses import dataclass, field, asdict
from typing import Any, Literal
import logging

logger = logging.getLogger(__name__)


class LoopDecisionAction(str, Enum):
    """Deterministic actions emitted by the WorkflowSupervisor."""
    REPEAT_STAGE = "repeat_stage"
    REQUEST_FEATURE_RESEARCH = "request_feature_research"
    TRANSITION = "transition"
    ESCALATE_STAGE3 = "escalate_stage3"
    RUN_STAGE4 = "run_stage4"
    RUN_STAGE5 = "run_stage5"
    STOP_REPAIR = "stop_repair"
    STOP_SUCCESS = "stop_success"


@dataclass
class BudgetLedger:
    """Tracking remaining execution loops, research calls, and HPO trials."""
    stage1_feature_rounds: int = 3
    stage2_family_loops: int = 2
    stage2_hpo_trials: int = 60
    stage3a_recipe_rounds: int = 2
    stage3b_structural_rounds: int = 2
    stage4_blend_rounds: int = 2
    research_calls_remaining: int = 8

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class StageReport:
    """Summary report emitted by a stage agent after execution."""
    stage_id: str  # "stage_1", "stage_2", "stage_3a", "stage_3b", "stage_4", "stage_5"
    status: str  # "success", "plateau", "qa_failure", "error"
    val_score: float = 0.0
    val_std: float = 0.0
    metric_name: str = "accuracy"
    fold_scores: list[float] = field(default_factory=list)
    hypothesis_fingerprint: str = ""
    error_slices: list[dict[str, Any]] = field(default_factory=list)
    failure_classes: list[str] = field(default_factory=list)
    uncertainty_note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RedactedSchemaFacts:
    """Redacted dataset summary sent in browser research requests (zero raw rows)."""
    n_rows: int
    n_features: int
    task_type: str  # "binary", "multiclass", "regression"
    numeric_count: int = 0
    categorical_count: int = 0


@dataclass
class ResearchRequest:
    """Request contract sent to the ResearchBroker."""
    request_id: str
    stage: str
    requester: str
    question: str
    redacted_schema: RedactedSchemaFacts
    allowed_scope: list[str] = field(default_factory=lambda: ["official_docs", "papers"])
    timeout_seconds: int = 90

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ResearchBrief:
    """Structured brief returned by the ResearchBroker."""
    request_id: str
    status: str  # "complete", "blocked", "timed_out", "failed", "skipped"
    claims: list[str] = field(default_factory=list)
    source_urls: list[str] = field(default_factory=list)
    confidence: float = 0.0
    implementation_implications: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class LoopDecision:
    """Deterministic decision emitted by WorkflowSupervisor."""
    action: LoopDecisionAction
    source_stage: str
    target_stage: str | None = None
    reason_code: str = "normal"
    evidence_ids: list[str] = field(default_factory=list)
    hypothesis_fingerprint: str | None = None
    cost_estimate: dict[str, float] = field(default_factory=dict)
    budget_after: dict[str, Any] = field(default_factory=dict)
    confidence: float = 1.0

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["action"] = self.action.value if isinstance(self.action, LoopDecisionAction) else self.action
        return d
