"""
Supervisor & Agent Gateway Contracts for Vixana V5.

Defines typed dataclasses for AgentObservations, SupervisorQuestions,
SupervisorWorkOrders, and SupervisorTraces.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any
import logging

logger = logging.getLogger(__name__)


@dataclass
class AgentObservation:
    """Observation emitted by a stage agent to the supervisor."""
    observation_id: str
    run_id: str
    stage: str
    agent: str
    claim: str
    evidence_ids: list[str] = field(default_factory=list)
    uncertainty: str = ""
    unmet_need: str | None = None
    capability_gap: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SupervisorQuestion:
    """Targeted question sent by the supervisor to a specific stage agent."""
    question_id: str
    recipient: str  # "stage_1", "stage_2", "stage_3", "browser_agent"
    question: str
    allowed_evidence: list[str] = field(default_factory=list)
    response_schema: str = "json"
    deadline_seconds: int = 30
    confidence_floor: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SupervisorWorkOrder:
    """Typed work order dispatched by the supervisor to a stage agent."""
    order_id: str
    target_stage: str
    objective: str
    hypothesis: str
    required_evidence: list[str] = field(default_factory=list)
    max_trials: int = 10
    max_wall_seconds: int = 300
    parent_decision_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SupervisorTrace:
    """Immutable trace record logged to append-only event stream."""
    trace_id: str
    run_id: str
    event_type: str
    sender: str
    receiver: str
    payload: dict[str, Any] = field(default_factory=dict)
    timestamp: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ResearchResult:
    """Research findings returned by Browser/Research Agent."""
    request_id: str
    sources: list[str] = field(default_factory=list)
    claims: list[str] = field(default_factory=list)
    confidence: float = 0.0
    implementation_relevance: str = ""
    license_warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class EscalationDecision:
    """Explicit evidence-backed decision to escalate from Stage 2 to Stage 3."""
    decision_id: str
    source_stage: str = "stage_2"
    target_stage: str = "stage_3"
    reason: str = ""
    cv_plateau_score: float = 0.0
    hypothesis: str = ""
    evidence_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class FailureReport:
    """Structured report emitted when an agent or stage fails."""
    stage: str
    error_class: str
    message: str
    recoverable: bool = True
    suggested_rollback_stage: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

