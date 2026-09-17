"""
Vixana Brain V2 message schemas.

This module defines dependency-light typed messages used by Brain V2 agents
to communicate with each other.

Design goals:
- JSON serializable
- privacy-aware
- stage-aware
- trace-friendly
- safe for deterministic tests
- no heavy runtime dependencies

These messages are advisory communication objects only.
They must never mutate scores, models, exports, registry records, or
BestModelKeeper state.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, is_dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Mapping, Optional
from uuid import uuid4


JsonDict = Dict[str, Any]


class StageName(str, Enum):
    """Canonical Brain V2 stage names."""

    STAGE_1_DATA_REASONING = "stage_1_data_reasoning"
    STAGE_2_MODELING = "stage_2_modeling"
    STAGE_3_ADVANCED_LAB = "stage_3_advanced_lab"
    EVALUATION = "evaluation"
    EXPORT = "export"
    CROSS_STAGE = "cross_stage"


class AgentRole(str, Enum):
    """Canonical Brain V2 agent roles."""

    ORCHESTRATOR = "orchestrator"
    DATA_REASONER = "data_reasoner"
    TOOL_ROUTER = "tool_router"
    MODELING_REASONER = "modeling_reasoner"
    ADVANCED_LAB_REASONER = "advanced_lab_reasoner"
    RESEARCH_AGENT = "research_agent"
    CRITIC_AGENT = "critic_agent"
    RECOVERY_AGENT = "recovery_agent"
    GOD_SUPERVISOR = "god_supervisor"
    MEMORY_CURATOR = "memory_curator"
    EVIDENCE_LEDGER = "evidence_ledger"
    SYSTEM = "system"
    HUMAN = "human"


class MessageKind(str, Enum):
    """Supported message kinds between Brain V2 agents."""

    PROFILE_READY = "profile_ready"

    TOOL_DECISION_REQUEST = "tool_decision_request"
    TOOL_DECISION_RESPONSE = "tool_decision_response"

    KB_QUERY_REQUEST = "kb_query_request"
    KB_GUIDANCE_RESPONSE = "kb_guidance_response"

    SKILL_MATCH_REQUEST = "skill_match_request"
    SKILL_MATCH_RESPONSE = "skill_match_response"

    HYPOTHESIS_HANDOFF = "hypothesis_handoff"

    MODELING_PLAN_REQUEST = "modeling_plan_request"
    MODELING_PLAN_RESPONSE = "modeling_plan_response"

    CANDIDATE_SCORED = "candidate_scored"
    MODEL_COMPARISON_READY = "model_comparison_ready"

    CRITIC_REVIEW_REQUEST = "critic_review_request"
    CRITIC_REVIEW_RESPONSE = "critic_review_response"

    RECOVERY_REQUEST = "recovery_request"
    RECOVERY_RESPONSE = "recovery_response"

    SUPERVISOR_DECISION_REQUEST = "supervisor_decision_request"
    SUPERVISOR_DECISION_RESPONSE = "supervisor_decision_response"

    STAGE_TRANSITION_REQUEST = "stage_transition_request"
    STAGE_TRANSITION_RESPONSE = "stage_transition_response"

    ADVANCED_LAB_REQUEST = "advanced_lab_request"
    ADVANCED_LAB_RESPONSE = "advanced_lab_response"

    SEARCH_REQUEST = "search_request"
    SEARCH_RESPONSE = "search_response"

    MEMORY_QUERY_REQUEST = "memory_query_request"
    MEMORY_QUERY_RESPONSE = "memory_query_response"
    MEMORY_WRITE_REQUEST = "memory_write_request"
    MEMORY_WRITE_RESPONSE = "memory_write_response"

    REPORT_REQUEST = "report_request"
    REPORT_RESPONSE = "report_response"

    ERROR = "error"


class PrivacyClass(str, Enum):
    """Privacy class for the message payload."""

    PUBLIC = "public"
    SANITIZED_AGGREGATES_ONLY = "sanitized_aggregates_only"
    INTERNAL_SAFE = "internal_safe"
    NEEDS_REDACTION = "needs_redaction"
    BLOCKED_PRIVATE = "blocked_private"


class MessageDecision(str, Enum):
    """Common decision vocabulary for message payload summaries."""

    APPROVE = "approve"
    SKIP = "skip"
    DEFER = "defer"
    BLOCK = "block"
    REQUEST_MORE_EVIDENCE = "request_more_evidence"
    CONTINUE = "continue"


FORBIDDEN_PAYLOAD_KEYS = {
    "raw_rows",
    "rows",
    "samples",
    "sample_rows",
    "raw_target_values",
    "target_values",
    "file_path",
    "filepath",
    "path",
    "secret",
    "secrets",
    "token",
    "api_key",
    "password",
    "email",
    "phone",
    "address",
    "unique_ids",
    "identifiers",
}


def utc_now_iso() -> str:
    """Return an ISO timestamp in UTC."""

    return datetime.now(timezone.utc).isoformat()


def new_message_id(prefix: str = "msg") -> str:
    """Create a stable-looking unique message id."""

    safe_prefix = "".join(ch for ch in prefix.lower() if ch.isalnum() or ch == "_").strip("_")
    if not safe_prefix:
        safe_prefix = "msg"
    return f"{safe_prefix}_{uuid4().hex[:12]}"


def _enum_value(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    return value


def to_json_safe(value: Any) -> Any:
    """
    Convert common Python/dataclass/enum objects into JSON-safe values.

    This function intentionally does not import numpy or pandas. If callers
    pass non-JSON-safe custom objects, they are converted to strings.
    """

    value = _enum_value(value)

    if value is None or isinstance(value, (str, int, float, bool)):
        return value

    if hasattr(value, "item") and callable(value.item):
        try:
            return to_json_safe(value.item())
        except Exception:
            pass

    if is_dataclass(value):
        return to_json_safe(asdict(value))

    if isinstance(value, Mapping):
        return {str(k): to_json_safe(v) for k, v in value.items()}

    if isinstance(value, (list, tuple, set)):
        return [to_json_safe(v) for v in value]

    return str(value)


def contains_forbidden_payload_key(payload: Mapping[str, Any]) -> List[str]:
    """
    Return forbidden keys found anywhere in a nested mapping.

    This is a key-name guard only. It does not inspect actual values.
    Use SearchRedactionTool for deeper privacy review before external calls.
    """

    found: List[str] = []

    def walk(obj: Any, path: str = "") -> None:
        if isinstance(obj, Mapping):
            for key, val in obj.items():
                key_str = str(key)
                key_norm = key_str.lower().strip()
                full_path = f"{path}.{key_str}" if path else key_str
                if key_norm in FORBIDDEN_PAYLOAD_KEYS:
                    found.append(full_path)
                walk(val, full_path)
        elif isinstance(obj, (list, tuple)):
            for idx, item in enumerate(obj):
                walk(item, f"{path}[{idx}]")

    walk(payload)
    return found


@dataclass(frozen=True)
class EvidenceRef:
    """Reference to a trace event, report, artifact, or other evidence item."""

    evidence_id: str
    kind: str = "trace"
    path: Optional[str] = None
    summary: Optional[str] = None

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class AgentMessage:
    """
    Standard Brain V2 inter-agent message.

    Required fields mirror the global agent communication contract:
    - message_id
    - run_id
    - stage
    - sender
    - receiver
    - kind
    - payload_summary
    - input_refs
    - privacy_class
    - expected_output_schema
    - confidence
    """

    message_id: str
    run_id: str
    stage: StageName
    sender: AgentRole
    receiver: AgentRole
    kind: MessageKind
    payload_summary: str
    input_refs: List[EvidenceRef] = field(default_factory=list)
    privacy_class: PrivacyClass = PrivacyClass.SANITIZED_AGGREGATES_ONLY
    expected_output_schema: str = "JsonObject"
    confidence: float = 0.0
    payload: JsonDict = field(default_factory=dict)
    created_at: str = field(default_factory=utc_now_iso)
    trace_events_to_write: List[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        validate_agent_message(self)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "AgentMessage":
        refs = [
            EvidenceRef(
                evidence_id=str(ref.get("evidence_id", "")),
                kind=str(ref.get("kind", "trace")),
                path=ref.get("path"),
                summary=ref.get("summary"),
            )
            for ref in data.get("input_refs", []) or []
        ]

        return cls(
            message_id=str(data["message_id"]),
            run_id=str(data["run_id"]),
            stage=StageName(str(data["stage"])),
            sender=AgentRole(str(data["sender"])),
            receiver=AgentRole(str(data["receiver"])),
            kind=MessageKind(str(data["kind"])),
            payload_summary=str(data.get("payload_summary", "")),
            input_refs=refs,
            privacy_class=PrivacyClass(str(data.get("privacy_class", PrivacyClass.SANITIZED_AGGREGATES_ONLY.value))),
            expected_output_schema=str(data.get("expected_output_schema", "JsonObject")),
            confidence=float(data.get("confidence", 0.0)),
            payload=to_json_safe(data.get("payload", {})),
            created_at=str(data.get("created_at", utc_now_iso())),
            trace_events_to_write=[str(x) for x in data.get("trace_events_to_write", []) or []],
        )


@dataclass(frozen=True)
class ToolDecisionRequest:
    """Payload helper for asking Tool Router to choose tools."""

    stage: StageName
    reason: str
    available_tools: List[str] = field(default_factory=list)
    evidence_ids: List[str] = field(default_factory=list)
    constraints: JsonDict = field(default_factory=dict)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class SupervisorDecisionRequest:
    """Payload helper for asking God Supervisor for a stage decision."""

    current_stage: StageName
    target_score: Optional[float]
    best_score: Optional[float]
    evaluated_candidates: int
    families_tried: List[str] = field(default_factory=list)
    plateau_detected: bool = False
    reason: str = ""
    evidence_ids: List[str] = field(default_factory=list)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class CriticReviewRequest:
    """Payload helper for asking Critic Agent to review a proposed action."""

    review_kind: str
    proposed_action: str
    stage: StageName
    evidence_ids: List[str] = field(default_factory=list)
    risk_flags: List[str] = field(default_factory=list)
    payload_summary: str = ""

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class StageTransitionRequest:
    """Payload helper for stage transition requests."""

    from_stage: StageName
    to_stage: StageName
    reason: str
    requested_by: AgentRole
    evidence_ids: List[str] = field(default_factory=list)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


def validate_confidence(confidence: float) -> None:
    if not isinstance(confidence, (float, int)):
        raise TypeError("confidence must be numeric")
    if confidence < 0.0 or confidence > 1.0:
        raise ValueError("confidence must be between 0.0 and 1.0")


def validate_agent_message(message: AgentMessage) -> None:
    """Validate a Brain V2 message."""

    if not message.message_id:
        raise ValueError("message_id is required")
    if not message.run_id:
        raise ValueError("run_id is required")
    if not message.payload_summary:
        raise ValueError("payload_summary is required")
    if not message.expected_output_schema:
        raise ValueError("expected_output_schema is required")

    validate_confidence(float(message.confidence))

    if message.privacy_class == PrivacyClass.BLOCKED_PRIVATE:
        # BLOCKED_PRIVATE is valid only when the message is explicitly about
        # blocking or reporting privacy problems.
        if message.kind not in {
            MessageKind.ERROR,
            MessageKind.CRITIC_REVIEW_RESPONSE,
            MessageKind.SEARCH_RESPONSE,
        }:
            raise ValueError(
                "BLOCKED_PRIVATE messages are only valid for error, critic, or search responses"
            )

    forbidden_keys = contains_forbidden_payload_key(message.payload)
    if forbidden_keys and message.privacy_class != PrivacyClass.BLOCKED_PRIVATE:
        raise ValueError(
            "message payload contains forbidden privacy-sensitive key(s): "
            + ", ".join(forbidden_keys)
        )


def make_message(
    *,
    run_id: str,
    stage: StageName,
    sender: AgentRole,
    receiver: AgentRole,
    kind: MessageKind,
    payload_summary: str,
    expected_output_schema: str,
    confidence: float = 0.0,
    input_refs: Optional[List[EvidenceRef]] = None,
    privacy_class: PrivacyClass = PrivacyClass.SANITIZED_AGGREGATES_ONLY,
    payload: Optional[Mapping[str, Any]] = None,
    trace_events_to_write: Optional[List[str]] = None,
    message_id_prefix: str = "msg",
) -> AgentMessage:
    """Factory for standard agent messages."""

    return AgentMessage(
        message_id=new_message_id(message_id_prefix),
        run_id=run_id,
        stage=stage,
        sender=sender,
        receiver=receiver,
        kind=kind,
        payload_summary=payload_summary,
        input_refs=input_refs or [],
        privacy_class=privacy_class,
        expected_output_schema=expected_output_schema,
        confidence=float(confidence),
        payload=to_json_safe(payload or {}),
        trace_events_to_write=trace_events_to_write or [],
    )


def make_tool_decision_request_message(
    *,
    run_id: str,
    stage: StageName,
    sender: AgentRole,
    reason: str,
    available_tools: List[str],
    evidence_refs: Optional[List[EvidenceRef]] = None,
    constraints: Optional[Mapping[str, Any]] = None,
) -> AgentMessage:
    """Create a message asking Tool Router for a tool plan."""

    payload = ToolDecisionRequest(
        stage=stage,
        reason=reason,
        available_tools=available_tools,
        evidence_ids=[ref.evidence_id for ref in evidence_refs or []],
        constraints=to_json_safe(constraints or {}),
    ).to_dict()

    return make_message(
        run_id=run_id,
        stage=stage,
        sender=sender,
        receiver=AgentRole.TOOL_ROUTER,
        kind=MessageKind.TOOL_DECISION_REQUEST,
        payload_summary=reason,
        input_refs=evidence_refs or [],
        privacy_class=PrivacyClass.SANITIZED_AGGREGATES_ONLY,
        expected_output_schema="ToolDecisionPlan",
        confidence=0.8,
        payload=payload,
        trace_events_to_write=["tool_decision_request_created"],
        message_id_prefix="msg_tool",
    )


def make_supervisor_decision_request_message(
    *,
    run_id: str,
    current_stage: StageName,
    sender: AgentRole,
    target_score: Optional[float],
    best_score: Optional[float],
    evaluated_candidates: int,
    families_tried: Optional[List[str]] = None,
    plateau_detected: bool = False,
    reason: str = "",
    evidence_refs: Optional[List[EvidenceRef]] = None,
) -> AgentMessage:
    """Create a message asking God Supervisor for a stage decision."""

    payload = SupervisorDecisionRequest(
        current_stage=current_stage,
        target_score=target_score,
        best_score=best_score,
        evaluated_candidates=evaluated_candidates,
        families_tried=families_tried or [],
        plateau_detected=plateau_detected,
        reason=reason,
        evidence_ids=[ref.evidence_id for ref in evidence_refs or []],
    ).to_dict()

    return make_message(
        run_id=run_id,
        stage=StageName.CROSS_STAGE,
        sender=sender,
        receiver=AgentRole.GOD_SUPERVISOR,
        kind=MessageKind.SUPERVISOR_DECISION_REQUEST,
        payload_summary=reason or "Supervisor decision requested.",
        input_refs=evidence_refs or [],
        privacy_class=PrivacyClass.SANITIZED_AGGREGATES_ONLY,
        expected_output_schema="GodSupervisorDecision",
        confidence=0.8,
        payload=payload,
        trace_events_to_write=["supervisor_decision_request_created"],
        message_id_prefix="msg_supervisor",
    )


def make_error_message(
    *,
    run_id: str,
    stage: StageName,
    sender: AgentRole,
    receiver: AgentRole,
    error: str,
    evidence_refs: Optional[List[EvidenceRef]] = None,
) -> AgentMessage:
    """Create a safe error message."""

    return make_message(
        run_id=run_id,
        stage=stage,
        sender=sender,
        receiver=receiver,
        kind=MessageKind.ERROR,
        payload_summary=error,
        input_refs=evidence_refs or [],
        privacy_class=PrivacyClass.INTERNAL_SAFE,
        expected_output_schema="ErrorAcknowledgement",
        confidence=1.0,
        payload={"error": error},
        trace_events_to_write=["agent_message_error"],
        message_id_prefix="msg_error",
    )


__all__ = [
    "AgentMessage",
    "AgentRole",
    "CriticReviewRequest",
    "EvidenceRef",
    "JsonDict",
    "MessageDecision",
    "MessageKind",
    "PrivacyClass",
    "StageName",
    "StageTransitionRequest",
    "SupervisorDecisionRequest",
    "ToolDecisionRequest",
    "contains_forbidden_payload_key",
    "make_error_message",
    "make_message",
    "make_supervisor_decision_request_message",
    "make_tool_decision_request_message",
    "new_message_id",
    "to_json_safe",
    "utc_now_iso",
    "validate_agent_message",
    "validate_confidence",
]
