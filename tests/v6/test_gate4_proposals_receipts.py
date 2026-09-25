from __future__ import annotations

import json

from backend.automl.v6.agent_transport import (
    AgentCallRequest,
    AgentCallResult,
    AgentRole,
    BreakerState,
    FailureClass,
    GenerationBudgetLedger,
    ModelIdentity,
    scripted_success,
)
from backend.automl.v6.feature_programs import FeatureAdmissionAuthority
from backend.automl.v6.feature_proposals import (
    AttemptProcessingStatus,
    FeatureProposalAuthority,
)
from backend.automl.v6.gate4_policies import (
    AgentGenerationPolicy,
    FeatureGrammarPolicy,
)
from backend.automl.v6.gate4_receipts import (
    Gate4ReceiptKind,
    Gate4ReceiptStore,
)
from backend.automl.v6.gate4_types import (
    AdmissionStatus,
    AttemptOutcome,
    ExecutionMode,
    Origin,
)
from tests.v6.gate4_fixtures import (
    digest,
    feature_schema,
    proposal_response,
    valid_program_payload,
)


def request(logical: str, *, parent: str | None = None) -> AgentCallRequest:
    return AgentCallRequest(
        request_id=f"request_{logical}",
        run_id="run_v6_proposal_authority",
        role=AgentRole.FEATURE_PROPOSER,
        execution_mode=ExecutionMode.SCRIPTED,
        context_digest=digest("context"),
        feature_schema_digest=feature_schema().digest,
        prompt_template_version="prompt/1.0",
        prompt_digest=digest(f"prompt-{logical}"),
        grammar_version="vixana.feature-program/1.0",
        response_schema_version="vixana.v6.feature-proposal-response/1.0",
        parser_version="parser/1.0",
        generation_policy_digest=AgentGenerationPolicy().digest,
        model=ModelIdentity("qwen", digest("model"), digest("config")),
        logical_call_id=logical,
        retry_index=0,
        repair_parent_proposal_id=parent,
    )


def authority(tmp_path):
    store = Gate4ReceiptStore(
        tmp_path / "run_v6_proposal_authority",
        run_id="run_v6_proposal_authority",
        authorization_decision_id="decision_gate4_proposals",
    )
    return (
        FeatureProposalAuthority(
            admission=FeatureAdmissionAuthority(FeatureGrammarPolicy()),
            generation_policy=AgentGenerationPolicy(),
            receipt_store=store,
        ),
        store,
    )


def process(authority, call, response, schema):
    ledger = GenerationBudgetLedger(AgentGenerationPolicy())
    ledger.begin(call)
    ledger.finish(response)
    return authority.process(call, response, schema, ledger.snapshot())


def test_malformed_response_creates_attempt_receipt_but_no_proposal(tmp_path) -> None:
    proposals, store = authority(tmp_path)
    call = request("round_1")
    response = scripted_success(call, "{truncated")
    result = process(
        proposals,
        call,
        response,
        feature_schema(),
    )

    assert result.status is AttemptProcessingStatus.MALFORMED
    assert result.proposals == ()
    assert proposals.records == ()
    assert [receipt.kind for receipt in store.receipts] == [Gate4ReceiptKind.ATTEMPT]


def test_each_program_in_one_response_is_independently_admitted_and_receipted(tmp_path) -> None:
    proposals, store = authority(tmp_path)
    call = request("round_1")
    response = scripted_success(
        call,
        proposal_response(
            valid_program_payload("p1"),
            valid_program_payload("p2"),
            valid_program_payload("p3"),
        ),
    )
    result = process(
        proposals,
        call,
        response,
        feature_schema(),
    )

    assert result.status is AttemptProcessingStatus.PROCESSED
    assert len(result.proposals) == 3
    assert all(
        item.admission.status is AdmissionStatus.ADMITTED
        for item in result.proposals
    )
    assert [receipt.kind for receipt in store.receipts].count(
        Gate4ReceiptKind.PROPOSAL
    ) == 3
    assert [receipt.kind for receipt in store.receipts].count(
        Gate4ReceiptKind.ADMISSION
    ) == 3
    assert [receipt.kind for receipt in store.receipts].count(
        Gate4ReceiptKind.COMPILED_ARTIFACT
    ) == 3


def test_fifth_proposal_in_one_round_is_rejected_as_schema_content(tmp_path) -> None:
    proposals, store = authority(tmp_path)
    call = request("round_overflow")
    response = scripted_success(
        call,
        proposal_response(
            *(valid_program_payload(f"p{index}") for index in range(5))
        ),
    )
    result = process(proposals, call, response, feature_schema())
    assert result.status is AttemptProcessingStatus.MALFORMED
    assert result.proposals == ()
    assert proposals.records == ()
    assert [receipt.kind for receipt in store.receipts] == [Gate4ReceiptKind.ATTEMPT]


def test_repair_is_a_new_child_and_never_mutates_rejected_parent(tmp_path) -> None:
    proposals, _store = authority(tmp_path)
    bad = valid_program_payload("parent_bad")
    bad["input_columns"] = ["amount", "segment"]
    bad["nodes"][0]["input_refs"] = ["column:amount", "column:segment"]  # type: ignore[index]
    first_call = request("round_1")
    first_response = scripted_success(first_call, proposal_response(bad))
    first = process(
        proposals,
        first_call,
        first_response,
        feature_schema(),
    )
    assert first.proposals[0].admission.status is AdmissionStatus.REJECTED
    assert first.proposals[0].admission.repairable is True

    repair_call = request("repair_1", parent="parent_bad")
    repaired = valid_program_payload(
        "child_good", parent_proposal_id="parent_bad"
    )
    repair_response = scripted_success(repair_call, proposal_response(repaired))
    second = process(
        proposals,
        repair_call,
        repair_response,
        feature_schema(),
    )

    assert second.proposals[0].admission.status is AdmissionStatus.ADMITTED
    records = {record.proposal.proposal_id: record for record in proposals.records}
    assert records["parent_bad"].admission.status is AdmissionStatus.REJECTED
    assert records["child_good"].proposal.parent_proposal_id == "parent_bad"
    assert records["parent_bad"].digest != records["child_good"].digest

    restarted = Gate4ReceiptStore.load(
        tmp_path / "run_v6_proposal_authority",
        run_id="run_v6_proposal_authority",
        authorization_decision_id="decision_gate4_proposals",
    )
    repair_attempt = next(
        receipt
        for receipt in restarted.receipts
        if receipt.kind is Gate4ReceiptKind.ATTEMPT
        and dict(receipt.bindings)["repair_parent_proposal_id"] == "parent_bad"
    )
    bindings = dict(repair_attempt.bindings)
    assert bindings["parent_rejection_reason"] == "TYPE_MISMATCH"
    assert bindings["parent_rejection_stage"] == "DETERMINISTIC_ADMISSION"
    assert bindings["role"] == "FEATURE_PROPOSER"
    assert bindings["context_digest"] == repair_call.context_digest
    assert bindings["feature_schema_digest"] == repair_call.feature_schema_digest
    assert bindings["prompt_digest"] == repair_call.prompt_digest
    assert bindings["grammar_version"] == repair_call.grammar_version
    assert bindings["model_digest"] == repair_call.model.model_digest
    assert bindings["generation_policy_digest"] == repair_call.generation_policy_digest
    assert bindings["repair_calls"] == "1"
    assert bindings["attempt_outcome"] == "SUCCEEDED"


def test_repair_of_admitted_or_unknown_parent_is_rejected(tmp_path) -> None:
    proposals, _store = authority(tmp_path)
    normal = request("round_1")
    normal_response = scripted_success(
        normal, proposal_response(valid_program_payload("already_good"))
    )
    process(
        proposals,
        normal,
        normal_response,
        feature_schema(),
    )
    repair = request("repair_1", parent="already_good")
    repair_response = scripted_success(
        repair,
        proposal_response(
            valid_program_payload("child", parent_proposal_id="already_good")
        ),
    )
    result = process(
        proposals,
        repair,
        repair_response,
        feature_schema(),
    )
    assert result.status is AttemptProcessingStatus.REPAIR_PARENT_INVALID
    assert "child" not in {record.proposal.proposal_id for record in proposals.records}


def test_failed_repair_retains_parent_and_failure_after_restart(tmp_path) -> None:
    proposals, _store = authority(tmp_path)
    bad = valid_program_payload("repairable_parent")
    bad["input_columns"] = ["amount", "segment"]
    bad["nodes"][0]["input_refs"] = ["column:amount", "column:segment"]  # type: ignore[index]
    parent_call = request("round_parent")
    process(
        proposals,
        parent_call,
        scripted_success(parent_call, proposal_response(bad)),
        feature_schema(),
    )
    repair_call = request("failed_repair", parent="repairable_parent")
    failed = AgentCallResult(
        request_digest=repair_call.digest,
        origin=Origin.MODEL_AUTHORED,
        execution_mode=ExecutionMode.SCRIPTED,
        outcome=AttemptOutcome.FAILED,
        failure_class=FailureClass.TRANSPORT_SERVICE,
        reason_code="SCRIPTED_OUTAGE",
        response_text=None,
        response_digest=None,
        original_response_digest=None,
        token_usage=None,
        elapsed_ms=7,
        breaker_state=BreakerState.CLOSED,
        raw_payload_retained=False,
    )
    result = process(proposals, repair_call, failed, feature_schema())
    assert result.status is AttemptProcessingStatus.TRANSPORT_FAILED

    restarted = Gate4ReceiptStore.load(
        tmp_path / "run_v6_proposal_authority",
        run_id="run_v6_proposal_authority",
        authorization_decision_id="decision_gate4_proposals",
    )
    receipt = next(
        item
        for item in restarted.receipts
        if item.kind is Gate4ReceiptKind.ATTEMPT
        and dict(item.bindings)["attempt_id"] == repair_call.request_id
    )
    bindings = dict(receipt.bindings)
    assert bindings["repair_parent_proposal_id"] == "repairable_parent"
    assert bindings["parent_rejection_reason"] == "TYPE_MISMATCH"
    assert bindings["attempt_outcome"] == "FAILED"
    assert bindings["failure_class"] == "TRANSPORT_SERVICE"


def test_receipt_chain_round_trips_and_detects_tampering(tmp_path) -> None:
    proposals, store = authority(tmp_path)
    call = request("round_1")
    response = scripted_success(call, proposal_response(valid_program_payload()))
    process(
        proposals,
        call,
        response,
        feature_schema(),
    )
    loaded = Gate4ReceiptStore.load(
        tmp_path / "run_v6_proposal_authority",
        run_id="run_v6_proposal_authority",
        authorization_decision_id="decision_gate4_proposals",
    )
    assert loaded.digest == store.digest

    path = sorted((tmp_path / "run_v6_proposal_authority" / "agent_receipts").glob("*.json"))[1]
    raw = json.loads(path.read_text())
    raw["bindings"][0][1] = digest("tampered")
    path.write_text(json.dumps(raw))
    try:
        Gate4ReceiptStore.load(
            tmp_path / "run_v6_proposal_authority",
            run_id="run_v6_proposal_authority",
            authorization_decision_id="decision_gate4_proposals",
        )
    except ValueError as exc:
        assert "digest" in str(exc) or "chain" in str(exc)
    else:
        raise AssertionError("tampered Gate 4 receipt must be rejected")
