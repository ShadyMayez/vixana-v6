"""Guarded scripted Gate 4 caller-to-beam vertical slice.

No learner is fitted and no empirical feature value is calculated.  Typed
operators may execute over the supplied synthetic dataset; evaluation values
come only from explicitly labeled scripted evidence.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .agent_context import AgentContextEnvelope
from .agent_transport import (
    AgentCallRequest,
    AgentCallResult,
    AgentRole,
    BreakerState,
    FailureClass,
    GenerationBudgetLedger,
    ModelIdentity,
    ModelRuntimeIdentity,
    ScriptedAgentTransport,
    scripted_success,
)
from .authorization import (
    AuthorizationDecision,
    ExecutionAuthorization,
    ExecutionGuard,
    WorkloadKind,
)
from .canonical import canonical_digest, to_primitive
from .contracts import (
    AgentAvailability,
    AgentExecutionStatus,
    CompletionState,
    TaskSpec,
)
from .feature_programs import (
    DeterministicFeatureExecutor,
    FeatureAdmissionAuthority,
    FeatureExecutionRequest,
    FeatureSchema,
    SyntheticDataset,
)
from .feature_proposals import FeatureProposalAuthority
from .feature_search import (
    FeatureEvaluationRequest,
    FeatureSearchAuthority,
    ScriptedEvaluationOutcome,
    ScriptedFeatureEvaluator,
)
from .gate4_manifest import Gate4RunManifest, build_gate4_manifest
from .gate4_policies import Gate4PolicySet
from .gate4_receipts import Gate4ReceiptKind, Gate4ReceiptStore
from .gate4_types import (
    AgentCompletionReason,
    AttemptOutcome,
    EvaluationOutcome,
    ExecutionMode,
    ExecutionOutcome,
    Origin,
)
from .lineage import RowSetIdentity
from .manifest import write_json_exclusive
from .policies import PolicySet


@dataclass(frozen=True, slots=True)
class ScriptedGeneration:
    role: AgentRole
    logical_call_id: str
    response_text: str | None
    retry_index: int = 0
    repair_parent_proposal_id: str | None = None
    token_usage: int | None = 0
    elapsed_ms: int = 0
    outcome: AttemptOutcome = AttemptOutcome.SUCCEEDED
    failure_class: FailureClass = FailureClass.NONE
    reason_code: str = "SCRIPTED_STRUCTURED_RESPONSE"

    def __post_init__(self) -> None:
        if not self.logical_call_id.strip() or self.retry_index < 0:
            raise ValueError("scripted generation identity and retry index are required")
        if self.outcome is AttemptOutcome.SUCCEEDED:
            if self.response_text is None or self.failure_class is not FailureClass.NONE:
                raise ValueError("successful scripted generations require response content")
        elif self.response_text is not None:
            raise ValueError("failed scripted generations cannot carry model content")


@dataclass(frozen=True, slots=True)
class Gate4ScriptedRequest:
    run_id: str
    task: TaskSpec
    base_policies: PolicySet
    gate4_policies: Gate4PolicySet
    schema: FeatureSchema
    context: AgentContextEnvelope
    model: ModelIdentity | ModelRuntimeIdentity
    generations: tuple[ScriptedGeneration, ...]
    synthetic_dataset: SyntheticDataset
    search_membership: RowSetIdentity
    evaluation_outcomes: tuple[ScriptedEvaluationOutcome, ...]
    cpu_incumbent_id: str
    cpu_incumbent_digest: str
    baseline_recipe_digest: str
    evaluation_method_id: str
    evaluation_config_digest: str
    fidelity_id: str
    resource_regime_digest: str
    output_root: str
    code_identity: str
    agent_requested: bool = True

    def __post_init__(self) -> None:
        if not self.run_id.startswith("run_v6_"):
            raise ValueError("Gate 4 request requires a V6 run identity")
        if self.context.feature_schema_digest != self.schema.digest:
            raise ValueError("agent context belongs to another feature schema")
        if self.synthetic_dataset.schema_digest != self.schema.digest:
            raise ValueError("synthetic execution data belongs to another schema")
        if not set(self.synthetic_dataset.row_ids).issubset(
            set(self.search_membership.row_ids)
        ):
            raise ValueError("synthetic execution rows must belong to Search")
        custody_digests = (
            self.cpu_incumbent_digest,
            self.baseline_recipe_digest,
            self.evaluation_config_digest,
            self.resource_regime_digest,
        )
        if any(len(value) != 64 for value in custody_digests):
            raise ValueError("Gate 4 request custody fields must be SHA-256 digests")
        if not self.output_root.strip() or not self.code_identity.strip():
            raise ValueError("Gate 4 output root and code identity are required")
        if not self.agent_requested and self.generations:
            raise ValueError("disabled agent path cannot carry generation work")

    @property
    def scope_digest(self) -> str:
        return canonical_digest(
            {
                "run_id": self.run_id,
                "task": self.task.digest,
                "base_policies": self.base_policies.manifest_entries(),
                "gate4_policies": self.gate4_policies.manifest_entries(),
                "schema": self.schema.digest,
                "context": self.context.digest,
                "model": self.model,
                "generations": self.generations,
                "synthetic_dataset": self.synthetic_dataset.digest,
                "search_membership": self.search_membership.digest,
                "evaluation_outcomes": self.evaluation_outcomes,
                "cpu_incumbent": (
                    self.cpu_incumbent_id,
                    self.cpu_incumbent_digest,
                ),
                "baseline_recipe": self.baseline_recipe_digest,
                "evaluation_method": self.evaluation_method_id,
                "evaluation_config": self.evaluation_config_digest,
                "fidelity": self.fidelity_id,
                "resource_regime": self.resource_regime_digest,
                "agent_requested": self.agent_requested,
                "code_identity": self.code_identity,
                "workload": WorkloadKind.SCRIPTED_TEST.value,
            }
        )


@dataclass(frozen=True, slots=True)
class Gate4RuntimeEvidence:
    capability: str
    producer: str
    consumer: str
    evidence_digest: str


@dataclass(frozen=True, slots=True)
class AgentFailureEvidence:
    stage: str
    failure_type: str
    reason_code: str
    detail_digest: str
    cpu_incumbent_digest: str

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class Gate4ScriptedResult:
    manifest: Gate4RunManifest
    manifest_path: str
    completion_state: CompletionState
    agent_availability: AgentAvailability
    agent_execution_status: AgentExecutionStatus
    agent_completion_reason: AgentCompletionReason
    cpu_incumbent_id: str
    cpu_incumbent_digest: str
    retained_proposal_ids: tuple[str, ...]
    proposal_record_digests: tuple[str, ...]
    execution_evidence_digests: tuple[str, ...]
    evaluation_evidence_digests: tuple[str, ...]
    budget_snapshot_digest: str
    receipt_store_digest: str
    receipt_paths: tuple[str, ...]
    trace: tuple[Gate4RuntimeEvidence, ...]
    agent_failure: AgentFailureEvidence | None = None
    scientific_evidence: bool = False

    def __post_init__(self) -> None:
        if self.scientific_evidence:
            raise ValueError("Gate 4 scripted result cannot claim scientific evidence")

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


class Gate4ScriptedEngine:
    def __init__(self, guard: ExecutionGuard | None = None) -> None:
        self._guard = guard or ExecutionGuard()
        self._active_stage = "NOT_STARTED"

    def execute(
        self,
        request: Gate4ScriptedRequest,
        *,
        authorization: ExecutionAuthorization | None,
    ) -> Gate4ScriptedResult:
        decision = self._guard.require(
            WorkloadKind.SCRIPTED_TEST,
            authorization,
            run_id=request.run_id,
            scope_digest=request.scope_digest,
        )
        try:
            return self._execute_authorized(request, decision=decision)
        except Exception as exc:
            return self._contained_agent_failure(request, decision, exc)

    def _execute_authorized(
        self,
        request: Gate4ScriptedRequest,
        *,
        decision: AuthorizationDecision,
    ) -> Gate4ScriptedResult:
        self._active_stage = "CONTEXT_VALIDATION"
        self._validate_context(request)
        run_directory = Path(request.output_root) / request.run_id
        self._active_stage = "MANIFEST_CONSTRUCTION"
        manifest = build_gate4_manifest(
            run_id=request.run_id,
            base_policies=request.base_policies,
            gate4_policies=request.gate4_policies,
            context_digest=request.context.digest,
            authorization_decision_id=decision.decision_id,
            authorization_digest=decision.authorization_digest,
            code_identity=request.code_identity,
        )
        manifest_path = run_directory / "gate4_manifest.json"
        self._active_stage = "MANIFEST_PERSISTENCE"
        write_json_exclusive(manifest_path, manifest.to_dict())
        self._active_stage = "RECEIPT_STORE_INITIALIZATION"
        receipts = Gate4ReceiptStore(
            run_directory,
            run_id=request.run_id,
            authorization_decision_id=decision.decision_id,
        )
        if not request.agent_requested:
            return self._disabled_result(request, manifest, manifest_path, receipts)

        admission = FeatureAdmissionAuthority(request.gate4_policies.grammar)
        proposals = FeatureProposalAuthority(
            admission=admission,
            generation_policy=request.gate4_policies.generation,
            receipt_store=receipts,
        )
        executor = DeterministicFeatureExecutor()
        evaluator = ScriptedFeatureEvaluator(request.evaluation_outcomes)
        search = FeatureSearchAuthority(
            policy=request.gate4_policies.evaluation,
            cpu_incumbent_id=request.cpu_incumbent_id,
            cpu_incumbent_digest=request.cpu_incumbent_digest,
            receipt_store=receipts,
        )
        ledger = GenerationBudgetLedger(request.gate4_policies.generation)
        trace: list[Gate4RuntimeEvidence] = []
        execution_digests: list[str] = []
        evaluation_digests: list[str] = []
        successful_execution_count = 0
        scored_count = 0
        semantic_response_digest: str | None = None
        degraded_reason: AgentCompletionReason | None = None

        for generation in request.generations:
            self._active_stage = "REQUEST_CONSTRUCTION"
            call = self._call_request(
                request,
                generation,
                semantic_response_digest=semantic_response_digest,
            )
            if (
                call.repair_parent_proposal_id is not None
                and not proposals.repair_parent_is_eligible(
                    call.repair_parent_proposal_id
                )
            ):
                self._active_stage = "REPAIR_ELIGIBILITY"
                result = self._repair_policy_rejection(call)
                processed = proposals.process(
                    call,
                    result,
                    request.schema,
                    ledger.snapshot(),
                )
                trace.append(
                    Gate4RuntimeEvidence(
                        capability="repair_policy_rejection",
                        producer="FeatureProposalAuthority",
                        consumer="GenerationBudgetLedger",
                        evidence_digest=processed.digest,
                    )
                )
                continue
            self._active_stage = "BUDGET_ACCOUNTING"
            if ledger.exhaustion_reason(call) is not None:
                degraded_reason = AgentCompletionReason.BUDGET_EXHAUSTED
                break
            ledger.begin(call)
            scripted_result = self._scripted_result(call, generation)
            self._active_stage = "TRANSPORT"
            result = ScriptedAgentTransport((scripted_result,)).send(call)
            self._active_stage = "BUDGET_ACCOUNTING"
            ledger.finish(result)
            if generation.role is AgentRole.SEMANTIC_ANALYST:
                self._active_stage = "RECEIPT_PERSISTENCE"
                receipts.append(
                    Gate4ReceiptKind.ATTEMPT,
                    payload=result,
                    bindings=(
                        ("request_digest", call.digest),
                        ("context_digest", request.context.digest),
                        ("role", generation.role.value),
                    ),
                )
                if result.outcome is AttemptOutcome.SUCCEEDED:
                    semantic_response_digest = result.response_digest
                else:
                    degraded_reason = self._degraded_reason(result)
                    break
                continue
            self._active_stage = "PROPOSAL_PROCESSING"
            processed = proposals.process(
                call,
                result,
                request.schema,
                ledger.snapshot(),
            )
            trace.append(
                Gate4RuntimeEvidence(
                    capability="proposal_admission",
                    producer="FeatureProposalAuthority",
                    consumer="DeterministicFeatureExecutor",
                    evidence_digest=processed.digest,
                )
            )
            if result.outcome is not AttemptOutcome.SUCCEEDED:
                degraded_reason = self._degraded_reason(result)
                break
            for lifecycle in processed.proposals:
                artifact = lifecycle.compiled_artifact
                if artifact is None:
                    continue
                self._active_stage = "EXECUTION_REQUEST"
                execution_request = FeatureExecutionRequest(
                    request_id=f"execute_{artifact.artifact_id}",
                    compiled_artifact_digest=artifact.digest,
                    dataset_digest=request.synthetic_dataset.digest,
                    schema_digest=request.schema.digest,
                    search_membership=request.search_membership,
                    execution_row_ids=request.synthetic_dataset.row_ids,
                    fitted_state_digests=(),
                    execution_policy_digest=request.gate4_policies.grammar.digest,
                )
                self._active_stage = "SYNTHETIC_EXECUTION"
                execution = executor.execute(
                    artifact,
                    execution_request,
                    request.synthetic_dataset,
                )
                execution_digests.append(execution.digest)
                self._active_stage = "RECEIPT_PERSISTENCE"
                receipts.append(
                    Gate4ReceiptKind.EXECUTION,
                    payload=execution,
                    bindings=(
                        ("proposal_digest", lifecycle.proposal.digest),
                        ("admission_digest", lifecycle.admission.digest),
                        ("compiled_artifact_digest", artifact.digest),
                        ("execution_request_digest", execution_request.digest),
                    ),
                )
                trace.append(
                    Gate4RuntimeEvidence(
                        capability="feature_execution",
                        producer="DeterministicFeatureExecutor",
                        consumer="ScriptedFeatureEvaluator",
                        evidence_digest=execution.digest,
                    )
                )
                if execution.outcome is not ExecutionOutcome.EXECUTED:
                    continue
                successful_execution_count += 1
                self._active_stage = "EVALUATION_REQUEST"
                evaluation_request = FeatureEvaluationRequest(
                    evaluation_id=f"evaluation_{lifecycle.proposal.proposal_id}",
                    proposal_id=lifecycle.proposal.proposal_id,
                    execution_evidence_digest=execution.digest,
                    compiled_artifact_digest=artifact.digest,
                    search_context_digest=request.context.digest,
                    search_membership_digest=request.search_membership.digest,
                    dataset_digest=request.synthetic_dataset.digest,
                    schema_digest=request.schema.digest,
                    baseline_recipe_digest=request.baseline_recipe_digest,
                    metric_id=request.task.metric.metric_id,
                    metric_direction=request.task.metric.direction,
                    evaluation_method_id=request.evaluation_method_id,
                    evaluation_config_digest=request.evaluation_config_digest,
                    fidelity_id=request.fidelity_id,
                    resource_regime_digest=request.resource_regime_digest,
                    exclusion_lineage_digest=None,
                    complexity_units=len(artifact.program.nodes),
                    requested_resource_units=len(request.synthetic_dataset.row_ids),
                )
                self._active_stage = "EVALUATION_VALIDATION"
                evaluation = evaluator.evaluate(evaluation_request, execution)
                evaluation_digests.append(evaluation.digest)
                if evaluation.outcome is EvaluationOutcome.SCORED:
                    scored_count += 1
                self._active_stage = "RECEIPT_PERSISTENCE"
                receipts.append(
                    Gate4ReceiptKind.EVALUATION,
                    payload=evaluation,
                    bindings=(
                        ("execution_evidence_digest", execution.digest),
                        ("evaluation_request_digest", evaluation_request.digest),
                        ("search_context_digest", request.context.digest),
                    ),
                )
                self._active_stage = "BEAM_UPDATE"
                transition = search.consider(evaluation_request, evaluation)
                trace.append(
                    Gate4RuntimeEvidence(
                        capability="feature_search_retention",
                        producer="FeatureSearchAuthority",
                        consumer="Search-only feature beam",
                        evidence_digest=transition.digest,
                    )
                )

        self._active_stage = "COMPLETION_MAPPING"
        admitted_count = sum(
            record.compiled_artifact is not None for record in proposals.records
        )
        completion_state, execution_status, completion_reason = self._completion(
            requested=True,
            degraded_reason=degraded_reason,
            parsed_count=len(proposals.records),
            admitted_count=admitted_count,
            executed_count=successful_execution_count,
            scored_count=scored_count,
            retained_count=len(search.state.entries),
        )
        snapshot = ledger.snapshot()
        completion_payload = {
            "completion_state": completion_state,
            "agent_execution_status": execution_status,
            "agent_completion_reason": completion_reason,
            "cpu_incumbent_digest": request.cpu_incumbent_digest,
            "feature_beam_digest": search.state.digest,
            "budget_snapshot": snapshot,
            "scientific_evidence": False,
        }
        self._active_stage = "COMPLETION_RECEIPT"
        receipts.append(
            Gate4ReceiptKind.AGENT_COMPLETION,
            payload=completion_payload,
            bindings=(
                ("manifest_digest", manifest.digest),
                ("cpu_incumbent_digest", request.cpu_incumbent_digest),
                ("feature_beam_digest", search.state.digest),
            ),
        )
        receipt_paths = tuple(
            str(path) for path in sorted((run_directory / "agent_receipts").glob("*.json"))
        )
        self._active_stage = "RESULT_FINALIZATION"
        return Gate4ScriptedResult(
            manifest=manifest,
            manifest_path=str(manifest_path),
            completion_state=completion_state,
            agent_availability=self._availability(completion_reason),
            agent_execution_status=execution_status,
            agent_completion_reason=completion_reason,
            cpu_incumbent_id=request.cpu_incumbent_id,
            cpu_incumbent_digest=request.cpu_incumbent_digest,
            retained_proposal_ids=tuple(entry.proposal_id for entry in search.state.entries),
            proposal_record_digests=tuple(record.digest for record in proposals.records),
            execution_evidence_digests=tuple(execution_digests),
            evaluation_evidence_digests=tuple(evaluation_digests),
            budget_snapshot_digest=snapshot.digest,
            receipt_store_digest=receipts.digest,
            receipt_paths=receipt_paths,
            trace=tuple(trace),
        )

    @staticmethod
    def _call_request(
        request: Gate4ScriptedRequest,
        generation: ScriptedGeneration,
        *,
        semantic_response_digest: str | None,
    ) -> AgentCallRequest:
        response_schema = (
            "vixana.v6.semantic-analysis/1.0"
            if generation.role is AgentRole.SEMANTIC_ANALYST
            else "vixana.v6.feature-proposal-response/1.0"
        )
        prompt_digest = canonical_digest(
            {
                "trusted_template": request.context.trusted_instruction_template_version,
                "untrusted_context": request.context.digest,
                "role": generation.role,
                "logical_call": generation.logical_call_id,
                "semantic_response": semantic_response_digest,
            }
        )
        return AgentCallRequest(
            request_id=f"request_{generation.logical_call_id}_{generation.retry_index}",
            run_id=request.run_id,
            role=generation.role,
            execution_mode=ExecutionMode.SCRIPTED,
            context_digest=request.context.digest,
            feature_schema_digest=request.schema.digest,
            prompt_template_version=request.context.trusted_instruction_template_version,
            prompt_digest=prompt_digest,
            grammar_version=request.gate4_policies.grammar.grammar_version,
            response_schema_version=response_schema,
            parser_version="vixana.gate4.parser/1.0",
            generation_policy_digest=request.gate4_policies.generation.digest,
            model=request.model,
            logical_call_id=generation.logical_call_id,
            retry_index=generation.retry_index,
            repair_parent_proposal_id=generation.repair_parent_proposal_id,
        )

    @staticmethod
    def _scripted_result(
        request: AgentCallRequest, generation: ScriptedGeneration
    ) -> AgentCallResult:
        if generation.outcome is AttemptOutcome.SUCCEEDED:
            return scripted_success(
                request,
                generation.response_text or "",
                token_usage=generation.token_usage,
                elapsed_ms=generation.elapsed_ms,
            )
        return AgentCallResult(
            request_digest=request.digest,
            origin=Origin.MODEL_AUTHORED,
            execution_mode=ExecutionMode.SCRIPTED,
            outcome=generation.outcome,
            failure_class=generation.failure_class,
            reason_code=generation.reason_code,
            response_text=None,
            response_digest=None,
            original_response_digest=None,
            token_usage=generation.token_usage,
            elapsed_ms=generation.elapsed_ms,
            breaker_state=BreakerState.CLOSED,
            raw_payload_retained=False,
        )

    @staticmethod
    def _repair_policy_rejection(request: AgentCallRequest) -> AgentCallResult:
        return AgentCallResult(
            request_digest=request.digest,
            origin=Origin.MODEL_AUTHORED,
            execution_mode=ExecutionMode.SCRIPTED,
            outcome=AttemptOutcome.REJECTED,
            failure_class=FailureClass.POLICY_AUTHORIZATION,
            reason_code="REPAIR_PARENT_NOT_ELIGIBLE",
            response_text=None,
            response_digest=None,
            original_response_digest=None,
            token_usage=None,
            elapsed_ms=0,
            breaker_state=BreakerState.CLOSED,
            raw_payload_retained=False,
        )

    @staticmethod
    def _degraded_reason(result: AgentCallResult) -> AgentCompletionReason:
        if result.failure_class is FailureClass.CANCELLATION:
            return AgentCompletionReason.CANCELLED
        if result.failure_class is FailureClass.BUDGET_EXHAUSTION:
            return AgentCompletionReason.BUDGET_EXHAUSTED
        if result.failure_class is FailureClass.REFUSAL:
            return AgentCompletionReason.REFUSED
        if result.failure_class is FailureClass.TRANSPORT_SERVICE:
            if result.reason_code == "BREAKER_OPEN":
                return AgentCompletionReason.BREAKER_OPEN
            return AgentCompletionReason.MODEL_UNAVAILABLE
        return AgentCompletionReason.INTERNAL_FAILURE

    @staticmethod
    def _availability(reason: AgentCompletionReason) -> AgentAvailability:
        if reason in {
            AgentCompletionReason.MODEL_UNAVAILABLE,
            AgentCompletionReason.BREAKER_OPEN,
        }:
            return AgentAvailability.UNAVAILABLE
        if reason is AgentCompletionReason.INTERNAL_FAILURE:
            return AgentAvailability.FAILED
        return AgentAvailability.AVAILABLE

    @staticmethod
    def _completion(
        *,
        requested: bool,
        degraded_reason: AgentCompletionReason | None,
        parsed_count: int,
        admitted_count: int,
        executed_count: int,
        scored_count: int,
        retained_count: int,
    ) -> tuple[CompletionState, AgentExecutionStatus, AgentCompletionReason]:
        if not requested:
            return (
                CompletionState.COMPLETED,
                AgentExecutionStatus.NOT_REQUESTED,
                AgentCompletionReason.NOT_REQUESTED,
            )
        if degraded_reason is not None:
            status = (
                AgentExecutionStatus.CANCELLED
                if degraded_reason is AgentCompletionReason.CANCELLED
                else AgentExecutionStatus.FAILED
            )
            return CompletionState.COMPLETED_DEGRADED, status, degraded_reason
        if parsed_count == 0:
            return (
                CompletionState.COMPLETED,
                AgentExecutionStatus.SUCCEEDED,
                AgentCompletionReason.NO_PARSED_PROPOSALS,
            )
        if admitted_count == 0:
            return (
                CompletionState.COMPLETED,
                AgentExecutionStatus.SUCCEEDED,
                AgentCompletionReason.NO_ADMITTED_FEATURES,
            )
        if executed_count == 0:
            return (
                CompletionState.COMPLETED,
                AgentExecutionStatus.SUCCEEDED,
                AgentCompletionReason.NO_EXECUTED_FEATURES,
            )
        if scored_count == 0:
            return (
                CompletionState.COMPLETED,
                AgentExecutionStatus.SUCCEEDED,
                AgentCompletionReason.NO_SCORED_FEATURES,
            )
        if retained_count == 0:
            return (
                CompletionState.COMPLETED,
                AgentExecutionStatus.SUCCEEDED,
                AgentCompletionReason.NO_RETAINED_FEATURES,
            )
        return (
            CompletionState.COMPLETED,
            AgentExecutionStatus.SUCCEEDED,
            AgentCompletionReason.BOUNDED_WORK_COMPLETE,
        )

    @staticmethod
    def _validate_context(request: Gate4ScriptedRequest) -> None:
        if request.context.policy_digest != request.gate4_policies.context.digest:
            raise ValueError("agent context policy identity mismatch")
        if request.context.feature_schema_digest != request.schema.digest:
            raise ValueError("agent context schema identity mismatch")
        if (
            request.context.trusted_instruction_template_version
            != request.gate4_policies.context.prompt_template_version
        ):
            raise ValueError("agent context prompt-template identity mismatch")
        protected = set(request.schema.protected_columns)
        if any(column.column_id in protected for column in request.context.columns):
            raise ValueError("agent context contains a protected column")

    def _contained_agent_failure(
        self,
        request: Gate4ScriptedRequest,
        decision: AuthorizationDecision,
        exc: Exception,
    ) -> Gate4ScriptedResult:
        run_directory = Path(request.output_root) / request.run_id
        manifest = build_gate4_manifest(
            run_id=request.run_id,
            base_policies=request.base_policies,
            gate4_policies=request.gate4_policies,
            context_digest=request.context.digest,
            authorization_decision_id=decision.decision_id,
            authorization_digest=decision.authorization_digest,
            code_identity=request.code_identity,
        )
        manifest_path = run_directory / "gate4_manifest.json"
        failure = AgentFailureEvidence(
            stage=self._active_stage,
            failure_type=type(exc).__name__,
            reason_code="OPTIONAL_AGENT_INTERNAL_FAILURE",
            detail_digest=canonical_digest(
                {
                    "failure_type": type(exc).__name__,
                    "detail": str(exc),
                    "stage": self._active_stage,
                }
            ),
            cpu_incumbent_digest=request.cpu_incumbent_digest,
        )
        receipts: Gate4ReceiptStore | None = None
        try:
            receipts = Gate4ReceiptStore.load(
                run_directory,
                run_id=request.run_id,
                authorization_decision_id=decision.decision_id,
            )
            receipts.append(
                Gate4ReceiptKind.AGENT_COMPLETION,
                payload={
                    "completion_state": CompletionState.COMPLETED_DEGRADED,
                    "agent_completion_reason": AgentCompletionReason.INTERNAL_FAILURE,
                    "failure": failure,
                    "cpu_incumbent_digest": request.cpu_incumbent_digest,
                    "scientific_evidence": False,
                },
                bindings=(
                    ("manifest_digest", manifest.digest),
                    ("failure_digest", failure.digest),
                    ("failure_stage", failure.stage),
                    ("cpu_incumbent_digest", request.cpu_incumbent_digest),
                ),
            )
        except Exception:
            # Receipt persistence is itself optional-path evidence.  Failure to
            # persist it cannot convert a valid CPU result into a core failure;
            # the immutable returned failure evidence remains authoritative.
            receipts = None
        receipt_paths = tuple(
            str(path)
            for path in sorted((run_directory / "agent_receipts").glob("*.json"))
        )
        receipt_digest = (
            receipts.digest
            if receipts is not None
            else canonical_digest(
                {
                    "receipt_persistence": "FAILED_OR_UNAVAILABLE",
                    "failure": failure.digest,
                    "existing_paths": receipt_paths,
                }
            )
        )
        return Gate4ScriptedResult(
            manifest=manifest,
            manifest_path=str(manifest_path),
            completion_state=CompletionState.COMPLETED_DEGRADED,
            agent_availability=AgentAvailability.FAILED,
            agent_execution_status=AgentExecutionStatus.FAILED,
            agent_completion_reason=AgentCompletionReason.INTERNAL_FAILURE,
            cpu_incumbent_id=request.cpu_incumbent_id,
            cpu_incumbent_digest=request.cpu_incumbent_digest,
            retained_proposal_ids=(),
            proposal_record_digests=(),
            execution_evidence_digests=(),
            evaluation_evidence_digests=(),
            budget_snapshot_digest=canonical_digest(
                {"budget_state": "UNAVAILABLE_AFTER_CONTAINED_FAILURE"}
            ),
            receipt_store_digest=receipt_digest,
            receipt_paths=receipt_paths,
            trace=(
                Gate4RuntimeEvidence(
                    capability="optional_agent_failure_containment",
                    producer=failure.stage,
                    consumer="CPU incumbent preservation",
                    evidence_digest=failure.digest,
                ),
            ),
            agent_failure=failure,
        )

    def _disabled_result(
        self,
        request: Gate4ScriptedRequest,
        manifest: Gate4RunManifest,
        manifest_path: Path,
        receipts: Gate4ReceiptStore,
    ) -> Gate4ScriptedResult:
        completion = {
            "completion_state": CompletionState.COMPLETED,
            "agent_execution_status": AgentExecutionStatus.NOT_REQUESTED,
            "agent_completion_reason": AgentCompletionReason.NOT_REQUESTED,
            "cpu_incumbent_digest": request.cpu_incumbent_digest,
            "scientific_evidence": False,
        }
        receipts.append(
            Gate4ReceiptKind.AGENT_COMPLETION,
            payload=completion,
            bindings=(
                ("manifest_digest", manifest.digest),
                ("cpu_incumbent_digest", request.cpu_incumbent_digest),
            ),
        )
        receipt_paths = tuple(
            str(path)
            for path in sorted((manifest_path.parent / "agent_receipts").glob("*.json"))
        )
        return Gate4ScriptedResult(
            manifest=manifest,
            manifest_path=str(manifest_path),
            completion_state=CompletionState.COMPLETED,
            agent_availability=AgentAvailability.DISABLED,
            agent_execution_status=AgentExecutionStatus.NOT_REQUESTED,
            agent_completion_reason=AgentCompletionReason.NOT_REQUESTED,
            cpu_incumbent_id=request.cpu_incumbent_id,
            cpu_incumbent_digest=request.cpu_incumbent_digest,
            retained_proposal_ids=(),
            proposal_record_digests=(),
            execution_evidence_digests=(),
            evaluation_evidence_digests=(),
            budget_snapshot_digest=canonical_digest({"agent": "not_requested"}),
            receipt_store_digest=receipts.digest,
            receipt_paths=receipt_paths,
            trace=(),
        )
