from __future__ import annotations

import json
from dataclasses import replace

import pytest

from backend.automl.v6.protected_evaluation import (
    ProtectedEvaluationAuthority,
    ProtectedEvaluationError,
    ProtectedEvaluationState,
)
from backend.automl.v6.receipts import ProtectedReceiptStore
from tests.v6.gate3_fixtures import make_gate3_fixture, receipt_store


def test_receipt_chain_replays_finalized_state(tmp_path) -> None:
    fixture = make_gate3_fixture(tmp_path)
    store = receipt_store(tmp_path, fixture)
    authority = ProtectedEvaluationAuthority(
        run_id=fixture.request.run_id,
        receipt_store=store,
        authorization_decision_id="decision_gate3_replay",
    )
    authority.preregister(fixture.preregistration, fixture.shortlist)
    authority.consume_promotion(fixture.evidence)
    authority.lock_refit()
    authority.record_refit(fixture.request.refit_outcome)
    authority.freeze_artifact(fixture.refit_artifact)
    authority.consume_terminal(fixture.request.terminal_evidence)
    loaded = ProtectedReceiptStore.load(
        tmp_path / fixture.request.run_id,
        run_id=fixture.request.run_id,
    )

    replayed = ProtectedEvaluationAuthority.replay(
        preregistration=fixture.preregistration,
        shortlist=fixture.shortlist,
        receipt_store=loaded,
        authorization_decision_id="decision_gate3_replay",
    )

    assert replayed.state is ProtectedEvaluationState.FINALIZED
    assert loaded.digest == store.digest


def test_replayed_rejection_preserves_consumed_promotion(tmp_path) -> None:
    fixture = make_gate3_fixture(tmp_path)
    store = receipt_store(tmp_path, fixture)
    authority = ProtectedEvaluationAuthority(
        run_id=fixture.request.run_id,
        receipt_store=store,
        authorization_decision_id="decision_gate3_rejected_replay",
    )
    authority.preregister(fixture.preregistration, fixture.shortlist)
    invalid = replace(
        fixture.evidence[0],
        promotion_row_set_digest="0" * 64,
    )
    with pytest.raises(ProtectedEvaluationError):
        authority.consume_promotion((invalid,))
    loaded = ProtectedReceiptStore.load(
        tmp_path / fixture.request.run_id,
        run_id=fixture.request.run_id,
    )
    replayed = ProtectedEvaluationAuthority.replay(
        preregistration=fixture.preregistration,
        shortlist=fixture.shortlist,
        receipt_store=loaded,
        authorization_decision_id="decision_gate3_rejected_replay",
    )

    assert replayed.state is ProtectedEvaluationState.PROMOTION_CONSUMED
    with pytest.raises(ProtectedEvaluationError, match="INVALID_PROTECTED_TRANSITION"):
        replayed.consume_promotion(fixture.evidence)


def test_receipt_content_tampering_is_detected(tmp_path) -> None:
    fixture = make_gate3_fixture(tmp_path)
    store = receipt_store(tmp_path, fixture)
    authority = ProtectedEvaluationAuthority(
        run_id=fixture.request.run_id,
        receipt_store=store,
        authorization_decision_id="decision_gate3_tamper",
    )
    authority.preregister(fixture.preregistration, fixture.shortlist)
    path = (
        tmp_path
        / fixture.request.run_id
        / "protected_receipts"
        / "0000_preregistration.json"
    )
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["payload_digest"] = "0" * 64
    path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="digest does not match"):
        ProtectedReceiptStore.load(
            tmp_path / fixture.request.run_id,
            run_id=fixture.request.run_id,
        )


def test_receipt_filename_tampering_is_detected(tmp_path) -> None:
    fixture = make_gate3_fixture(tmp_path)
    store = receipt_store(tmp_path, fixture)
    authority = ProtectedEvaluationAuthority(
        run_id=fixture.request.run_id,
        receipt_store=store,
        authorization_decision_id="decision_gate3_filename",
    )
    authority.preregister(fixture.preregistration, fixture.shortlist)
    directory = tmp_path / fixture.request.run_id / "protected_receipts"
    original = directory / "0000_preregistration.json"
    original.rename(directory / "0000_terminal_access.json")

    with pytest.raises(ValueError, match="filename"):
        ProtectedReceiptStore.load(
            tmp_path / fixture.request.run_id,
            run_id=fixture.request.run_id,
        )


@pytest.mark.parametrize(
    "binding_name",
    ("promotion_row_set_digest", "incumbent_artifact_digest"),
)
def test_promotion_custody_binding_tampering_is_detected(
    tmp_path, binding_name
) -> None:
    fixture = make_gate3_fixture(tmp_path)
    store = receipt_store(tmp_path, fixture)
    authority = ProtectedEvaluationAuthority(
        run_id=fixture.request.run_id,
        receipt_store=store,
        authorization_decision_id="decision_gate3_binding_tamper",
    )
    authority.preregister(fixture.preregistration, fixture.shortlist)
    authority.consume_promotion(fixture.evidence)
    path = (
        tmp_path
        / fixture.request.run_id
        / "protected_receipts"
        / "0001_promotion_access.json"
    )
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["bindings"] = [
        [name, "0" * 64 if name == binding_name else value]
        for name, value in payload["bindings"]
    ]
    path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="digest does not match"):
        ProtectedReceiptStore.load(
            tmp_path / fixture.request.run_id,
            run_id=fixture.request.run_id,
        )


def test_promotion_receipts_disclose_all_committed_custody_identities(tmp_path) -> None:
    fixture = make_gate3_fixture(tmp_path)
    store = receipt_store(tmp_path, fixture)
    authority = ProtectedEvaluationAuthority(
        run_id=fixture.request.run_id,
        receipt_store=store,
        authorization_decision_id="decision_gate3_binding_audit",
    )
    authority.preregister(fixture.preregistration, fixture.shortlist)
    decision = authority.consume_promotion(fixture.evidence)
    access = dict(store.receipts[1].bindings)
    decision_bindings = dict(store.receipts[2].bindings)
    promotion = fixture.preregistration.partitions[1]

    assert access["preregistration_digest"] == fixture.preregistration.digest
    assert access["shortlist_digest"] == fixture.shortlist.digest
    assert access["promotion_partition_digest"] == promotion.digest
    assert access["promotion_row_set_digest"] == promotion.rows.digest
    assert access["promotion_ordered_row_digest"] == promotion.ordered_rows.digest
    assert access["incumbent_artifact_digest"] == (
        fixture.preregistration.candidate("incumbent").promotion_artifact_digest
    )
    assert access["challenger_artifact:challenger_1"] == (
        fixture.preregistration.candidate("challenger_1").promotion_artifact_digest
    )
    assert decision_bindings[
        "comparison_evidence:comparison_challenger_1_vs_incumbent"
    ] == fixture.evidence[0].digest
    assert decision_bindings["promotion_decision_digest"] == decision.digest
