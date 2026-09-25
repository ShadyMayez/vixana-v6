from __future__ import annotations

import hashlib
from dataclasses import replace

import pytest

from backend.automl.v6.agent_transport import (
    AgentCallRequest,
    AgentCallResult,
    AgentRole,
    BreakerState,
    FailureClass,
    GenerationBudgetLedger,
    ModelIdentity,
    OllamaAgentTransport,
    ServiceCircuitBreaker,
    StoredRequestIdentity,
    StoredResponseArtifact,
    StoredResponseTransport,
    scripted_success,
)
from backend.automl.v6.authorization import AuthorizationRefused
from backend.automl.v6.gate4_policies import AgentGenerationPolicy
from backend.automl.v6.gate4_types import AttemptOutcome, ExecutionMode, Origin
from tests.v6.gate4_fixtures import digest


def call(
    *,
    mode: ExecutionMode = ExecutionMode.SCRIPTED,
    role: AgentRole = AgentRole.FEATURE_PROPOSER,
    logical: str = "proposal_round_1",
    retry: int = 0,
    parent: str | None = None,
    parser: str = "parser/1.0",
) -> AgentCallRequest:
    return AgentCallRequest(
        request_id=f"request_{logical}_{retry}",
        run_id="run_v6_transport",
        role=role,
        execution_mode=mode,
        context_digest=digest("context"),
        feature_schema_digest=digest("feature-schema"),
        prompt_template_version="prompt/1.0",
        prompt_digest=digest("prompt"),
        grammar_version="grammar/1.0",
        response_schema_version="proposal-schema/1.0",
        parser_version=parser,
        generation_policy_digest=AgentGenerationPolicy().digest,
        model=ModelIdentity("qwen3:4b-q4_K_M", digest("model"), digest("config")),
        logical_call_id=logical,
        retry_index=retry,
        repair_parent_proposal_id=parent,
    )


def failed_result(
    request: AgentCallRequest, failure: FailureClass
) -> AgentCallResult:
    return AgentCallResult(
        request_digest=request.digest,
        origin=Origin.MODEL_AUTHORED,
        execution_mode=request.execution_mode,
        outcome=AttemptOutcome.FAILED,
        failure_class=failure,
        reason_code=failure.value,
        response_text=None,
        response_digest=None,
        original_response_digest=None,
        token_usage=None,
        elapsed_ms=5,
        breaker_state=BreakerState.CLOSED,
        raw_payload_retained=False,
    )


def test_live_authorization_denial_precedes_client_or_socket_creation() -> None:
    created = []

    def forbidden_factory():
        created.append(True)
        raise AssertionError("client creation must be unreachable without authorization")

    transport = OllamaAgentTransport(client_factory=forbidden_factory)
    request = call(mode=ExecutionMode.LIVE)

    with pytest.raises(AuthorizationRefused):
        transport.send(request, authorization=None)
    assert created == []
    assert transport.breaker.consecutive_service_failures == 0


def test_service_breaker_ignores_content_failures_and_non_live_modes() -> None:
    breaker = ServiceCircuitBreaker()
    live = call(mode=ExecutionMode.LIVE)
    scripted = call(mode=ExecutionMode.SCRIPTED)

    breaker.record(failed_result(live, FailureClass.SCHEMA_CONTENT))
    breaker.record(failed_result(scripted, FailureClass.TRANSPORT_SERVICE))
    assert breaker.state is BreakerState.CLOSED
    breaker.record(failed_result(live, FailureClass.TRANSPORT_SERVICE))
    assert breaker.consecutive_service_failures == 1
    breaker.record(failed_result(live, FailureClass.TRANSPORT_SERVICE))
    assert breaker.state is BreakerState.OPEN


def test_live_success_resets_service_failure_count_without_content_coercion() -> None:
    breaker = ServiceCircuitBreaker()
    live = call(mode=ExecutionMode.LIVE)
    breaker.record(failed_result(live, FailureClass.TRANSPORT_SERVICE))
    response = "{}"
    success = AgentCallResult(
        request_digest=live.digest,
        origin=Origin.MODEL_AUTHORED,
        execution_mode=ExecutionMode.LIVE,
        outcome=AttemptOutcome.SUCCEEDED,
        failure_class=FailureClass.NONE,
        reason_code="SUCCESS",
        response_text=response,
        response_digest=hashlib.sha256(response.encode()).hexdigest(),
        original_response_digest=hashlib.sha256(response.encode()).hexdigest(),
        token_usage=1,
        elapsed_ms=1,
        breaker_state=BreakerState.CLOSED,
        raw_payload_retained=True,
    )
    breaker.record(success)
    assert breaker.consecutive_service_failures == 0


def test_cache_replay_requires_exact_prompt_model_grammar_parser_and_policy_identity() -> None:
    replay_request = call(mode=ExecutionMode.REPLAY)
    response = '{"protocol_version":"x","proposals":[]}'
    response_digest = hashlib.sha256(response.encode()).hexdigest()
    artifact = StoredResponseArtifact(
        cache_key=replay_request.cache_key,
        response_text=response,
        response_digest=response_digest,
        original_request_identity=StoredRequestIdentity.from_request(
            replay_request
        ),
    )
    transport = StoredResponseTransport(artifact, mode=ExecutionMode.REPLAY)

    result = transport.send(replay_request)
    assert result.execution_mode is ExecutionMode.REPLAY
    assert result.origin is Origin.MODEL_AUTHORED
    assert result.token_usage == 0
    assert result.original_response_digest == response_digest

    changed_parser = call(mode=ExecutionMode.REPLAY, parser="parser/2.0")
    rejected = transport.send(changed_parser)
    assert rejected.outcome is AttemptOutcome.FAILED
    assert rejected.reason_code == "CACHE_REPLAY_IDENTITY_MISMATCH"

    for changed in (
        replace(replay_request, response_schema_version="proposal-schema/2.0"),
        replace(replay_request, prompt_template_version="prompt/2.0"),
        replace(replay_request, grammar_version="grammar/2.0"),
        replace(replay_request, context_digest=digest("other-context")),
        replace(
            replay_request,
            feature_schema_digest=digest("other-feature-schema"),
        ),
        replace(
            replay_request,
            generation_policy_digest=digest("other-generation-policy"),
        ),
    ):
        result = transport.send(changed)
        assert result.outcome is AttemptOutcome.FAILED
        assert result.reason_code == "CACHE_REPLAY_IDENTITY_MISMATCH"


@pytest.mark.parametrize(
    "changed_model",
    (
        ModelIdentity("other-name", digest("model"), digest("config")),
        ModelIdentity("qwen3:4b-q4_K_M", digest("other-model"), digest("config")),
        ModelIdentity("qwen3:4b-q4_K_M", digest("model"), digest("other-config")),
    ),
)
def test_cache_key_cannot_override_mismatched_stored_model_provenance(
    changed_model,
) -> None:
    replay_request = call(mode=ExecutionMode.REPLAY)
    response = "{}"
    original = StoredRequestIdentity.from_request(replay_request)
    forged_identity = StoredRequestIdentity(
        role=original.role,
        context_digest=original.context_digest,
        feature_schema_digest=original.feature_schema_digest,
        prompt_template_version=original.prompt_template_version,
        prompt_digest=original.prompt_digest,
        grammar_version=original.grammar_version,
        response_schema_version=original.response_schema_version,
        parser_version=original.parser_version,
        generation_policy_digest=original.generation_policy_digest,
        model=changed_model,
        logical_call_id=original.logical_call_id,
        retry_index=original.retry_index,
        repair_parent_proposal_id=original.repair_parent_proposal_id,
        cache_key=replay_request.cache_key,
    )
    artifact = StoredResponseArtifact(
        cache_key=replay_request.cache_key,
        response_text=response,
        response_digest=hashlib.sha256(response.encode()).hexdigest(),
        original_request_identity=forged_identity,
    )
    result = StoredResponseTransport(
        artifact, mode=ExecutionMode.REPLAY
    ).send(replay_request)
    assert result.outcome is AttemptOutcome.FAILED
    assert result.reason_code == "CACHE_REPLAY_IDENTITY_MISMATCH"


def test_physical_retries_consume_attempts_but_not_extra_logical_rounds() -> None:
    ledger = GenerationBudgetLedger(AgentGenerationPolicy())
    first = call(logical="proposal_round_1", retry=0)
    retry = call(logical="proposal_round_1", retry=1)

    for request in (first, retry):
        ledger.begin(request)
        ledger.finish(scripted_success(request, "{}", token_usage=None, elapsed_ms=10))
    snapshot = ledger.snapshot()
    assert snapshot.physical_attempts == 2
    assert snapshot.proposal_rounds == 1
    assert snapshot.unknown_token_attempts == 2
    assert snapshot.cumulative_elapsed_ms == 20


def test_repair_consumes_repair_and_global_physical_budgets() -> None:
    ledger = GenerationBudgetLedger(AgentGenerationPolicy())
    repair = call(logical="repair_1", parent="rejected_proposal")
    ledger.begin(repair)
    ledger.finish(scripted_success(repair, "{}", token_usage=5, elapsed_ms=2))

    snapshot = ledger.snapshot()
    assert snapshot.physical_attempts == 1
    assert snapshot.repair_calls == 1
    assert snapshot.proposal_rounds == 0
    assert snapshot.measured_tokens == 5


def test_second_distinct_semantic_call_is_refused_by_budget() -> None:
    ledger = GenerationBudgetLedger(AgentGenerationPolicy())
    first = call(role=AgentRole.SEMANTIC_ANALYST, logical="semantic_1")
    second = call(role=AgentRole.SEMANTIC_ANALYST, logical="semantic_2")
    ledger.begin(first)
    ledger.finish(scripted_success(first, "{}"))
    with pytest.raises(RuntimeError, match="SEMANTIC_CALL_BUDGET_EXHAUSTED"):
        ledger.begin(second)


def test_third_repair_and_fourth_proposal_round_are_refused_before_send() -> None:
    repairs = GenerationBudgetLedger(AgentGenerationPolicy())
    sent = 0
    for index in (1, 2):
        request = call(
            logical=f"repair_{index}", parent=f"rejected_{index}"
        )
        repairs.begin(request)
        sent += 1
        repairs.finish(scripted_success(request, "{}"))
    third = call(logical="repair_3", parent="rejected_3")
    with pytest.raises(RuntimeError, match="REPAIR_CALL_BUDGET_EXHAUSTED"):
        repairs.begin(third)
    assert sent == 2
    assert repairs.snapshot().physical_attempts == 2

    rounds = GenerationBudgetLedger(AgentGenerationPolicy())
    sent = 0
    for index in (1, 2, 3):
        request = call(logical=f"proposal_round_{index}")
        rounds.begin(request)
        sent += 1
        rounds.finish(scripted_success(request, "{}"))
    fourth = call(logical="proposal_round_4")
    with pytest.raises(RuntimeError, match="PROPOSAL_ROUND_BUDGET_EXHAUSTED"):
        rounds.begin(fourth)
    assert sent == 3
    assert rounds.snapshot().physical_attempts == 3


def test_cumulative_generation_time_exhaustion_prevents_next_transport_call() -> None:
    ledger = GenerationBudgetLedger(AgentGenerationPolicy())
    first = call(logical="proposal_round_1")
    ledger.begin(first)
    ledger.finish(
        scripted_success(first, "{}", elapsed_ms=300_000, token_usage=1)
    )
    second = call(logical="proposal_round_2")
    sent = 1
    with pytest.raises(RuntimeError, match="GENERATION_TIME_BUDGET_EXHAUSTED"):
        ledger.begin(second)
    assert sent == 1
    assert ledger.snapshot().physical_attempts == 1
    assert ledger.snapshot().exhausted is True


def test_cache_replay_and_scripted_results_neither_open_nor_reset_breaker() -> None:
    breaker = ServiceCircuitBreaker()
    live = call(mode=ExecutionMode.LIVE)
    breaker.record(failed_result(live, FailureClass.TRANSPORT_SERVICE))
    assert breaker.consecutive_service_failures == 1

    replay_request = call(mode=ExecutionMode.REPLAY)
    response = "{}"
    artifact = StoredResponseArtifact(
        cache_key=replay_request.cache_key,
        response_text=response,
        response_digest=hashlib.sha256(response.encode()).hexdigest(),
        original_request_identity=StoredRequestIdentity.from_request(
            replay_request
        ),
    )
    replay = StoredResponseTransport(
        artifact, mode=ExecutionMode.REPLAY, breaker=breaker
    ).send(replay_request)
    breaker.record(replay)
    scripted_request = call(mode=ExecutionMode.SCRIPTED)
    breaker.record(scripted_success(scripted_request, "{}"))
    assert breaker.consecutive_service_failures == 1
    assert breaker.state is BreakerState.CLOSED
