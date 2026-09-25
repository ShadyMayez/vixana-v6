from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from backend.automl.v6.agent_transport import (
    GenerationBudgetLedger,
    ScriptedAgentTransport,
)
from backend.automl.v6.agent_transport import AgentRole, FailureClass
from backend.automl.v6.authorization import AuthorizationRefused, ExecutionAuthorization
from backend.automl.v6.contracts import (
    AgentAvailability,
    AgentExecutionStatus,
    CompletionState,
)
from backend.automl.v6.gate4_engine import (
    Gate4ScriptedEngine,
    ScriptedGeneration,
)
from backend.automl.v6.feature_search import ScriptedEvaluationOutcome
from backend.automl.v6.gate4_policies import (
    FeatureEvaluationPolicy,
    FeatureRankingRule,
)
from backend.automl.v6.gate4_receipts import Gate4ReceiptStore
from backend.automl.v6.gate4_types import (
    AgentCompletionReason,
    AttemptOutcome,
    EvaluationOutcome,
)
from tests.v6.gate4_fixtures import make_gate4_request, proposal_response


def test_scripted_vertical_slice_reaches_beam_only_through_exact_authorities(tmp_path) -> None:
    request, authorization = make_gate4_request(tmp_path)
    result = Gate4ScriptedEngine().execute(request, authorization=authorization)

    assert result.completion_state is CompletionState.COMPLETED
    assert result.agent_execution_status is AgentExecutionStatus.SUCCEEDED
    assert result.agent_completion_reason is AgentCompletionReason.BOUNDED_WORK_COMPLETE
    assert result.retained_proposal_ids == ("proposal_ratio",)
    assert len(result.proposal_record_digests) == 1
    assert len(result.execution_evidence_digests) == 1
    assert len(result.evaluation_evidence_digests) == 1
    assert result.cpu_incumbent_id == "cpu_incumbent"
    assert result.cpu_incumbent_digest == request.cpu_incumbent_digest
    assert result.scientific_evidence is False
    assert [item.capability for item in result.trace] == [
        "proposal_admission",
        "feature_execution",
        "feature_search_retention",
    ]

    manifest = json.loads(Path(result.manifest_path).read_text())
    assert len(manifest["base_policy_identities"]) == 6
    assert len(manifest["gate4_policy_identities"]) == 4
    assert manifest["scientific_evidence"] is False
    receipts = Gate4ReceiptStore.load(
        tmp_path / request.run_id,
        run_id=request.run_id,
        authorization_decision_id=result.manifest.authorization_decision_id,
    )
    assert receipts.digest == result.receipt_store_digest


def test_scripted_engine_refuses_missing_or_wrong_authorization_before_artifacts(tmp_path) -> None:
    request, _authorization = make_gate4_request(tmp_path)
    with pytest.raises(AuthorizationRefused):
        Gate4ScriptedEngine().execute(request, authorization=None)
    assert not (tmp_path / request.run_id).exists()

    wrong = ExecutionAuthorization.implementation_only(
        authorization_id="auth_v6_wrong_gate4",
        declared_run_id=request.run_id,
        scope_digest="0" * 64,
    )
    with pytest.raises(AuthorizationRefused):
        Gate4ScriptedEngine().execute(request, authorization=wrong)


def test_agent_disabled_is_clean_cpu_completion_not_degradation(tmp_path) -> None:
    request, authorization = make_gate4_request(tmp_path, agent_requested=False)
    result = Gate4ScriptedEngine().execute(request, authorization=authorization)

    assert result.completion_state is CompletionState.COMPLETED
    assert result.agent_availability is AgentAvailability.DISABLED
    assert result.agent_execution_status is AgentExecutionStatus.NOT_REQUESTED
    assert result.agent_completion_reason is AgentCompletionReason.NOT_REQUESTED
    assert result.retained_proposal_ids == ()
    assert result.cpu_incumbent_digest == request.cpu_incumbent_digest


def test_zero_useful_features_is_clean_completed_run(tmp_path) -> None:
    request, _authorization = make_gate4_request(tmp_path)
    malformed = ScriptedGeneration(
        role=AgentRole.FEATURE_PROPOSER,
        logical_call_id="proposal_round_1",
        response_text="{malformed",
    )
    changed = replace(
        request,
        run_id="run_v6_gate4_no_features",
        generations=(malformed,),
        evaluation_outcomes=(),
    )
    authorization = ExecutionAuthorization.implementation_only(
        authorization_id="auth_v6_gate4_no_features",
        declared_run_id=changed.run_id,
        scope_digest=changed.scope_digest,
    )
    result = Gate4ScriptedEngine().execute(changed, authorization=authorization)

    assert result.completion_state is CompletionState.COMPLETED
    assert result.agent_completion_reason is AgentCompletionReason.NO_PARSED_PROPOSALS
    assert result.cpu_incumbent_digest == changed.cpu_incumbent_digest


def test_requested_agent_transport_failure_degrades_but_preserves_cpu_result(tmp_path) -> None:
    request, _authorization = make_gate4_request(tmp_path)
    unavailable = ScriptedGeneration(
        role=AgentRole.FEATURE_PROPOSER,
        logical_call_id="proposal_round_1",
        response_text=None,
        outcome=AttemptOutcome.FAILED,
        failure_class=FailureClass.TRANSPORT_SERVICE,
        reason_code="MODEL_UNAVAILABLE",
    )
    changed = replace(
        request,
        run_id="run_v6_gate4_unavailable",
        generations=(unavailable,),
        evaluation_outcomes=(),
    )
    authorization = ExecutionAuthorization.implementation_only(
        authorization_id="auth_v6_gate4_unavailable",
        declared_run_id=changed.run_id,
        scope_digest=changed.scope_digest,
    )
    result = Gate4ScriptedEngine().execute(changed, authorization=authorization)

    assert result.completion_state is CompletionState.COMPLETED_DEGRADED
    assert result.agent_completion_reason is AgentCompletionReason.MODEL_UNAVAILABLE
    assert result.agent_availability is AgentAvailability.UNAVAILABLE
    assert result.agent_execution_status is AgentExecutionStatus.FAILED
    assert result.cpu_incumbent_digest == changed.cpu_incumbent_digest
    assert result.scientific_evidence is False


def test_fitted_proposal_can_be_admitted_but_not_scored_without_state(tmp_path) -> None:
    request, _authorization = make_gate4_request(tmp_path)
    fitted = {
        "program_id": "fitted_frequency",
        "grammar_version": "vixana.feature-program/1.0",
        "input_columns": ["segment"],
        "nodes": [
            {
                "node_id": "frequency",
                "operator_id": "FREQUENCY_TIER",
                "input_refs": ["column:segment"],
                "output_type": "NUMERIC",
                "parameters": {},
            }
        ],
        "output_node_id": "frequency",
        "rationale": "fitted state required",
        "parent_proposal_id": None,
    }
    changed = replace(
        request,
        run_id="run_v6_gate4_fitted_unavailable",
        generations=(
            ScriptedGeneration(
                role=AgentRole.FEATURE_PROPOSER,
                logical_call_id="proposal_round_1",
                response_text=proposal_response(fitted),
            ),
        ),
        evaluation_outcomes=(),
    )
    authorization = ExecutionAuthorization.implementation_only(
        authorization_id="auth_v6_gate4_fitted",
        declared_run_id=changed.run_id,
        scope_digest=changed.scope_digest,
    )
    result = Gate4ScriptedEngine().execute(changed, authorization=authorization)

    assert len(result.proposal_record_digests) == 1
    assert len(result.execution_evidence_digests) == 1
    assert result.evaluation_evidence_digests == ()
    assert result.retained_proposal_ids == ()
    assert result.completion_state is CompletionState.COMPLETED
    assert result.agent_completion_reason is AgentCompletionReason.NO_EXECUTED_FEATURES


def test_all_parsed_proposals_rejected_reports_no_admitted_features(tmp_path) -> None:
    request, _authorization = make_gate4_request(tmp_path)
    rejected = {
        "program_id": "rejected_type",
        "grammar_version": "vixana.feature-program/1.0",
        "input_columns": ["amount", "segment"],
        "nodes": [
            {
                "node_id": "bad",
                "operator_id": "SAFE_DIVIDE",
                "input_refs": ["column:amount", "column:segment"],
                "output_type": "NUMERIC",
                "parameters": {},
            }
        ],
        "output_node_id": "bad",
        "rationale": "rejected",
        "parent_proposal_id": None,
    }
    changed = replace(
        request,
        run_id="run_v6_gate4_all_rejected",
        generations=(
            ScriptedGeneration(
                role=AgentRole.FEATURE_PROPOSER,
                logical_call_id="proposal_round_1",
                response_text=proposal_response(rejected),
            ),
        ),
        evaluation_outcomes=(),
    )
    authorization = ExecutionAuthorization.implementation_only(
        authorization_id="auth_v6_gate4_all_rejected",
        declared_run_id=changed.run_id,
        scope_digest=changed.scope_digest,
    )
    result = Gate4ScriptedEngine().execute(changed, authorization=authorization)
    assert result.completion_state is CompletionState.COMPLETED
    assert result.agent_completion_reason is AgentCompletionReason.NO_ADMITTED_FEATURES


def test_executed_but_unscored_and_scored_but_unretained_are_distinct(tmp_path) -> None:
    request, _authorization = make_gate4_request(tmp_path)
    timed_out = replace(
        request,
        run_id="run_v6_gate4_unscored",
        evaluation_outcomes=(
            ScriptedEvaluationOutcome(
                "proposal_ratio",
                EvaluationOutcome.TIMED_OUT,
                reason_code="SCRIPTED_TIMEOUT",
            ),
        ),
    )
    authorization = ExecutionAuthorization.implementation_only(
        authorization_id="auth_v6_gate4_unscored",
        declared_run_id=timed_out.run_id,
        scope_digest=timed_out.scope_digest,
    )
    unscored = Gate4ScriptedEngine().execute(
        timed_out, authorization=authorization
    )
    assert unscored.completion_state is CompletionState.COMPLETED
    assert unscored.agent_completion_reason is AgentCompletionReason.NO_SCORED_FEATURES

    one_se_policies = replace(
        request.gate4_policies,
        evaluation=FeatureEvaluationPolicy(
            ranking_rule=FeatureRankingRule.ONE_STANDARD_ERROR
        ),
    )
    not_retained = replace(
        request,
        run_id="run_v6_gate4_not_retained",
        gate4_policies=one_se_policies,
        evaluation_outcomes=(
            ScriptedEvaluationOutcome(
                "proposal_ratio",
                EvaluationOutcome.SCORED,
                score=0.8,
                standard_error=None,
            ),
        ),
    )
    authorization = ExecutionAuthorization.implementation_only(
        authorization_id="auth_v6_gate4_not_retained",
        declared_run_id=not_retained.run_id,
        scope_digest=not_retained.scope_digest,
    )
    retained = Gate4ScriptedEngine().execute(
        not_retained, authorization=authorization
    )
    assert retained.completion_state is CompletionState.COMPLETED
    assert retained.agent_completion_reason is AgentCompletionReason.NO_RETAINED_FEATURES


@pytest.mark.parametrize(
    ("target", "method"),
    (
        ("context", "_validate_context"),
        ("transport", "send"),
        ("budget", "begin"),
    ),
)
def test_optional_boundary_exceptions_are_contained(
    tmp_path, monkeypatch, target, method
) -> None:
    request, authorization = make_gate4_request(tmp_path)

    def explode(*_args, **_kwargs):
        raise RuntimeError(f"{target} exploded")

    owner = {
        "context": Gate4ScriptedEngine,
        "transport": ScriptedAgentTransport,
        "budget": GenerationBudgetLedger,
    }[target]
    monkeypatch.setattr(owner, method, explode)
    result = Gate4ScriptedEngine().execute(request, authorization=authorization)

    assert result.completion_state is CompletionState.COMPLETED_DEGRADED
    assert result.agent_completion_reason is AgentCompletionReason.INTERNAL_FAILURE
    assert result.agent_availability is AgentAvailability.FAILED
    assert result.cpu_incumbent_digest == request.cpu_incumbent_digest
    assert result.agent_failure is not None
    assert result.scientific_evidence is False


@pytest.mark.parametrize(
    "boundary",
    ("parser", "admission", "compiler", "executor", "evaluator", "beam", "receipt"),
)
def test_downstream_optional_exceptions_cannot_escape(
    tmp_path, monkeypatch, boundary
) -> None:
    from backend.automl.v6.feature_programs import (
        DeterministicFeatureExecutor,
        FeatureAdmissionAuthority,
    )
    from backend.automl.v6.feature_search import (
        FeatureSearchAuthority,
        ScriptedFeatureEvaluator,
    )
    from backend.automl.v6.gate4_receipts import Gate4ReceiptStore
    import backend.automl.v6.feature_proposals as proposal_module

    request, authorization = make_gate4_request(tmp_path)

    def explode(*_args, **_kwargs):
        raise RuntimeError(f"{boundary} exploded")

    target = {
        "parser": (proposal_module, "parse_feature_program"),
        "admission": (FeatureAdmissionAuthority, "admit"),
        "compiler": (FeatureAdmissionAuthority, "compile"),
        "executor": (DeterministicFeatureExecutor, "execute"),
        "evaluator": (ScriptedFeatureEvaluator, "evaluate"),
        "beam": (FeatureSearchAuthority, "consider"),
        "receipt": (Gate4ReceiptStore, "append"),
    }[boundary]
    monkeypatch.setattr(target[0], target[1], explode)
    result = Gate4ScriptedEngine().execute(request, authorization=authorization)

    assert result.completion_state is CompletionState.COMPLETED_DEGRADED
    assert result.agent_completion_reason is AgentCompletionReason.INTERNAL_FAILURE
    assert result.cpu_incumbent_digest == request.cpu_incumbent_digest
    assert result.agent_failure is not None


def test_breaker_open_short_circuits_remaining_scripted_work(tmp_path) -> None:
    request, _authorization = make_gate4_request(tmp_path)
    breaker = ScriptedGeneration(
        role=AgentRole.FEATURE_PROPOSER,
        logical_call_id="proposal_round_1",
        response_text=None,
        outcome=AttemptOutcome.FAILED,
        failure_class=FailureClass.TRANSPORT_SERVICE,
        reason_code="BREAKER_OPEN",
    )
    unreachable = ScriptedGeneration(
        role=AgentRole.FEATURE_PROPOSER,
        logical_call_id="proposal_round_2",
        response_text=proposal_response(),
    )
    changed = replace(
        request,
        run_id="run_v6_gate4_breaker_open",
        generations=(breaker, unreachable),
        evaluation_outcomes=(),
    )
    authorization = ExecutionAuthorization.implementation_only(
        authorization_id="auth_v6_gate4_breaker",
        declared_run_id=changed.run_id,
        scope_digest=changed.scope_digest,
    )
    result = Gate4ScriptedEngine().execute(changed, authorization=authorization)
    assert result.completion_state is CompletionState.COMPLETED_DEGRADED
    assert result.agent_completion_reason is AgentCompletionReason.BREAKER_OPEN
    assert result.agent_availability is AgentAvailability.UNAVAILABLE
    attempts = [
        json.loads(Path(path).read_text())
        for path in result.receipt_paths
        if path.endswith("_attempt.json")
    ]
    assert len(attempts) == 1
    assert result.cpu_incumbent_digest == changed.cpu_incumbent_digest


@pytest.mark.parametrize(
    ("failure_class", "expected_reason", "expected_status"),
    (
        (
            FailureClass.REFUSAL,
            AgentCompletionReason.REFUSED,
            AgentExecutionStatus.FAILED,
        ),
        (
            FailureClass.CANCELLATION,
            AgentCompletionReason.CANCELLED,
            AgentExecutionStatus.CANCELLED,
        ),
    ),
)
def test_refusal_and_cancellation_are_typed_degraded_results(
    tmp_path, failure_class, expected_reason, expected_status
) -> None:
    request, _authorization = make_gate4_request(tmp_path)
    generation = ScriptedGeneration(
        role=AgentRole.FEATURE_PROPOSER,
        logical_call_id="proposal_round_1",
        response_text=None,
        outcome=(
            AttemptOutcome.CANCELLED
            if failure_class is FailureClass.CANCELLATION
            else AttemptOutcome.REJECTED
        ),
        failure_class=failure_class,
        reason_code=failure_class.value,
    )
    changed = replace(
        request,
        run_id=f"run_v6_gate4_{failure_class.value.lower()}",
        generations=(generation,),
        evaluation_outcomes=(),
    )
    authorization = ExecutionAuthorization.implementation_only(
        authorization_id=f"auth_v6_gate4_{failure_class.value.lower()}",
        declared_run_id=changed.run_id,
        scope_digest=changed.scope_digest,
    )
    result = Gate4ScriptedEngine().execute(changed, authorization=authorization)
    assert result.completion_state is CompletionState.COMPLETED_DEGRADED
    assert result.agent_completion_reason is expected_reason
    assert result.agent_execution_status is expected_status
    assert result.cpu_incumbent_digest == changed.cpu_incumbent_digest
