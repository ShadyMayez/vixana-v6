"""One-way Gate 4 proposal lifecycle and deterministic admission authority."""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import Enum
from typing import Any

from .agent_transport import (
    AgentCallRequest,
    AgentCallResult,
    AgentRole,
    FailureClass,
    GenerationBudgetSnapshot,
)
from .canonical import canonical_digest
from .feature_programs import (
    AdmissionDecision,
    CompiledFeatureArtifact,
    FeatureAdmissionAuthority,
    FeatureProgram,
    FeatureSchema,
    parse_feature_program,
)
from .feature_identity import FeatureIdentityMap
from .gate4_policies import AgentGenerationPolicy
from .gate4_receipts import Gate4ReceiptKind, Gate4ReceiptStore
from .gate4_types import AdmissionStatus, AttemptOutcome, Origin


PROPOSAL_PROTOCOL_VERSION = "vixana.v6.feature-proposal-response/1.0"


class AttemptProcessingStatus(str, Enum):
    PROCESSED = "PROCESSED"
    MALFORMED = "MALFORMED"
    TRANSPORT_FAILED = "TRANSPORT_FAILED"
    REPAIR_PARENT_INVALID = "REPAIR_PARENT_INVALID"


@dataclass(frozen=True, slots=True)
class ProposalRecord:
    proposal_id: str
    attempt_request_digest: str
    response_digest: str
    program: FeatureProgram
    parent_proposal_id: str | None
    origin: Origin

    def __post_init__(self) -> None:
        if self.origin is not Origin.MODEL_AUTHORED:
            raise ValueError("Gate 4 model proposal records require model authorship")
        if self.proposal_id != self.program.program_id:
            raise ValueError("proposal and feature-program identities must match")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class ProposalLifecycleRecord:
    proposal: ProposalRecord
    admission: AdmissionDecision
    compiled_artifact: CompiledFeatureArtifact | None

    def __post_init__(self) -> None:
        admitted = self.admission.status is AdmissionStatus.ADMITTED
        if admitted != (self.compiled_artifact is not None):
            raise ValueError("only admitted proposals carry compiled artifacts")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class AttemptProcessingResult:
    request_digest: str
    call_result_digest: str
    status: AttemptProcessingStatus
    reason_code: str
    proposals: tuple[ProposalLifecycleRecord, ...]
    repair_call: bool
    schema_version: str = PROPOSAL_PROTOCOL_VERSION

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class AttemptReceiptEvidence:
    request: AgentCallRequest
    result: AgentCallResult
    budget_snapshot: GenerationBudgetSnapshot
    repair_parent_proposal_id: str | None
    parent_admission_digest: str | None
    parent_rejection_reason: str | None
    parent_rejection_stage: str | None

    @property
    def digest(self) -> str:
        return canonical_digest(self)


class FeatureProposalAuthority:
    """May advance artifacts, but cannot invent execution or scoring evidence."""

    def __init__(
        self,
        *,
        admission: FeatureAdmissionAuthority,
        generation_policy: AgentGenerationPolicy,
        receipt_store: Gate4ReceiptStore,
        feature_identity_map: FeatureIdentityMap | None = None,
    ) -> None:
        self._admission = admission
        self._policy = generation_policy
        self._receipts = receipt_store
        self._feature_identity_map = feature_identity_map
        self._records: dict[str, ProposalLifecycleRecord] = {}

    @property
    def records(self) -> tuple[ProposalLifecycleRecord, ...]:
        return tuple(self._records[key] for key in sorted(self._records))

    def repair_parent_is_eligible(self, proposal_id: str) -> bool:
        parent = self._records.get(proposal_id)
        return bool(
            parent is not None
            and parent.admission.status is AdmissionStatus.REJECTED
            and parent.admission.repairable
        )

    def process(
        self,
        request: AgentCallRequest,
        result: AgentCallResult,
        schema: FeatureSchema,
        budget_snapshot: GenerationBudgetSnapshot,
    ) -> AttemptProcessingResult:
        if request.role is not AgentRole.FEATURE_PROPOSER:
            raise ValueError("feature proposal authority accepts only proposer calls")
        if result.request_digest != request.digest:
            raise ValueError("agent result belongs to another request")
        parent = (
            self._records.get(request.repair_parent_proposal_id)
            if request.repair_parent_proposal_id is not None
            else None
        )
        attempt_evidence = AttemptReceiptEvidence(
            request=request,
            result=result,
            budget_snapshot=budget_snapshot,
            repair_parent_proposal_id=request.repair_parent_proposal_id,
            parent_admission_digest=(parent.admission.digest if parent else None),
            parent_rejection_reason=(
                parent.admission.reason.value
                if parent is not None
                and parent.admission.status is AdmissionStatus.REJECTED
                else None
            ),
            parent_rejection_stage=(
                "DETERMINISTIC_ADMISSION"
                if parent is not None
                and parent.admission.status is AdmissionStatus.REJECTED
                else None
            ),
        )
        self._receipts.append(
            Gate4ReceiptKind.ATTEMPT,
            payload=attempt_evidence,
            bindings=(
                ("attempt_id", request.request_id),
                ("request_digest", request.digest),
                ("result_digest", result.digest),
                (
                    "repair_parent_proposal_id",
                    request.repair_parent_proposal_id or "NONE",
                ),
                (
                    "parent_admission_digest",
                    parent.admission.digest if parent is not None else "NONE",
                ),
                (
                    "parent_rejection_reason",
                    attempt_evidence.parent_rejection_reason or "NONE",
                ),
                (
                    "parent_rejection_stage",
                    attempt_evidence.parent_rejection_stage or "NONE",
                ),
                ("role", request.role.value),
                ("context_digest", request.context_digest),
                ("feature_schema_digest", request.feature_schema_digest),
                ("prompt_digest", request.prompt_digest),
                ("prompt_template_version", request.prompt_template_version),
                ("grammar_version", request.grammar_version),
                ("response_schema_version", request.response_schema_version),
                ("parser_version", request.parser_version),
                ("model_name", request.model.model_name),
                ("model_digest", request.model.model_digest),
                (
                    "generation_config_digest",
                    request.model.generation_config_digest,
                ),
                ("model_runtime_digest", request.model.digest),
                ("generation_policy_digest", request.generation_policy_digest),
                ("execution_mode", request.execution_mode.value),
                ("physical_attempts", str(budget_snapshot.physical_attempts)),
                ("semantic_calls", str(budget_snapshot.semantic_calls)),
                ("proposal_rounds", str(budget_snapshot.proposal_rounds)),
                ("repair_calls", str(budget_snapshot.repair_calls)),
                (
                    "cumulative_elapsed_ms",
                    str(budget_snapshot.cumulative_elapsed_ms),
                ),
                ("measured_tokens", str(budget_snapshot.measured_tokens)),
                (
                    "unknown_token_attempts",
                    str(budget_snapshot.unknown_token_attempts),
                ),
                ("budget_exhausted", str(budget_snapshot.exhausted).lower()),
                ("budget_reason", budget_snapshot.reason_code),
                ("attempt_outcome", result.outcome.value),
                ("failure_class", result.failure_class.value),
                ("raw_payload_retained", str(result.raw_payload_retained).lower()),
            ),
        )
        if request.repair_parent_proposal_id is not None:
            if (
                parent is None
                or parent.admission.status is not AdmissionStatus.REJECTED
                or not parent.admission.repairable
            ):
                return AttemptProcessingResult(
                    request_digest=request.digest,
                    call_result_digest=result.digest,
                    status=AttemptProcessingStatus.REPAIR_PARENT_INVALID,
                    reason_code="REPAIR_REQUIRES_REPAIRABLE_REJECTED_PARENT",
                    proposals=(),
                    repair_call=True,
                )
        if result.outcome is not AttemptOutcome.SUCCEEDED:
            return AttemptProcessingResult(
                request_digest=request.digest,
                call_result_digest=result.digest,
                status=AttemptProcessingStatus.TRANSPORT_FAILED,
                reason_code=result.reason_code,
                proposals=(),
                repair_call=request.repair_parent_proposal_id is not None,
            )
        try:
            payload = json.loads(result.response_text or "")
            if not isinstance(payload, dict) or set(payload) != {
                "protocol_version",
                "proposals",
            }:
                raise ValueError("proposal response must contain only protocol_version and proposals")
            if payload["protocol_version"] != PROPOSAL_PROTOCOL_VERSION:
                raise ValueError("proposal response protocol version mismatch")
            proposals = payload["proposals"]
            if not isinstance(proposals, list):
                raise ValueError("proposals must be a list")
            if not 1 <= len(proposals) <= self._policy.proposals_per_round:
                raise ValueError("proposal response violates the independently receipted proposal ceiling")
            parsed = tuple(
                parse_feature_program(
                    self._feature_identity_map.resolve_program_payload(raw)
                    if self._feature_identity_map is not None else raw,
                    origin=Origin.MODEL_AUTHORED,
                )
                for raw in proposals
            )
            if len({program.program_id for program in parsed}) != len(parsed):
                raise ValueError("proposal identities must be unique within a response")
            if any(program.program_id in self._records for program in parsed):
                raise ValueError("proposal identities cannot overwrite prior history")
            expected_parent = request.repair_parent_proposal_id
            if any(program.parent_proposal_id != expected_parent for program in parsed):
                raise ValueError("proposal repair ancestry does not match the request")
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            # A malformed payload creates no proposal and is therefore never a repair.
            return AttemptProcessingResult(
                request_digest=request.digest,
                call_result_digest=result.digest,
                status=AttemptProcessingStatus.MALFORMED,
                reason_code=f"SCHEMA_CONTENT_INVALID:{type(exc).__name__}",
                proposals=(),
                repair_call=request.repair_parent_proposal_id is not None,
            )

        records: list[ProposalLifecycleRecord] = []
        for program in parsed:
            proposal = ProposalRecord(
                proposal_id=program.program_id,
                attempt_request_digest=request.digest,
                response_digest=result.response_digest or "",
                program=program,
                parent_proposal_id=program.parent_proposal_id,
                origin=Origin.MODEL_AUTHORED,
            )
            self._receipts.append(
                Gate4ReceiptKind.PROPOSAL,
                payload=proposal,
                bindings=(
                    ("proposal_id", proposal.proposal_id),
                    ("program_digest", program.digest),
                    ("attempt_request_digest", request.digest),
                    ("model_runtime_digest", request.model.digest),
                    ("prompt_digest", request.prompt_digest),
                    ("context_digest", request.context_digest),
                    ("generation_config_digest", request.model.generation_config_digest),
                ),
            )
            decision = self._admission.admit(program, schema)
            self._receipts.append(
                Gate4ReceiptKind.ADMISSION,
                payload=decision,
                bindings=(
                    ("proposal_digest", proposal.digest),
                    ("program_digest", program.digest),
                    ("schema_digest", schema.digest),
                ),
            )
            artifact = None
            if decision.status is AdmissionStatus.ADMITTED:
                artifact = self._admission.compile(program, schema, decision)
                self._receipts.append(
                    Gate4ReceiptKind.COMPILED_ARTIFACT,
                    payload=artifact,
                    bindings=(
                        ("proposal_digest", proposal.digest),
                        ("admission_digest", decision.digest),
                        ("compiled_artifact_digest", artifact.digest),
                    ),
                )
            record = ProposalLifecycleRecord(proposal, decision, artifact)
            self._records[program.program_id] = record
            records.append(record)
        return AttemptProcessingResult(
            request_digest=request.digest,
            call_result_digest=result.digest,
            status=AttemptProcessingStatus.PROCESSED,
            reason_code="PROPOSALS_INDEPENDENTLY_PROCESSED",
            proposals=tuple(records),
            repair_call=request.repair_parent_proposal_id is not None,
        )

    @staticmethod
    def classify_content_failure(result: AttemptProcessingResult) -> FailureClass:
        if result.status is AttemptProcessingStatus.MALFORMED:
            return FailureClass.SCHEMA_CONTENT
        return FailureClass.NONE
