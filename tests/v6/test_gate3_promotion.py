from __future__ import annotations

from dataclasses import replace

import pytest

from backend.automl.v6.protected_evaluation import (
    PromotionSupportStatus,
    ProtectedEvaluationAuthority,
    ProtectedEvaluationError,
    ProtectedEvaluationState,
)
from backend.automl.v6.receipts import ReceiptKind
from tests.v6.gate3_fixtures import make_gate3_fixture, receipt_store


def authority_at_preregistration(tmp_path, *, challenger_count: int = 1):
    fixture = make_gate3_fixture(tmp_path, challenger_count=challenger_count)
    store = receipt_store(tmp_path, fixture)
    authority = ProtectedEvaluationAuthority(
        run_id=fixture.request.run_id,
        receipt_store=store,
        authorization_decision_id="decision_gate3_tests",
    )
    authority.preregister(fixture.preregistration, fixture.shortlist)
    return fixture, store, authority


def test_holm_is_applied_to_exact_preregistered_family(tmp_path) -> None:
    fixture, _store, authority = authority_at_preregistration(
        tmp_path, challenger_count=2
    )

    decision = authority.consume_promotion(fixture.evidence)
    adjusted = {
        item.comparison_id: item.adjusted_p_value for item in decision.comparisons
    }

    assert adjusted == {
        "comparison_challenger_1_vs_incumbent": pytest.approx(0.02),
        "comparison_challenger_2_vs_incumbent": pytest.approx(0.02),
    }
    assert decision.selected_candidate_id == "challenger_2"
    assert all(
        item.status is PromotionSupportStatus.SUPPORTED
        for item in decision.comparisons
    )


def test_unresolved_comparison_retains_incumbent_without_claiming_equivalence(tmp_path) -> None:
    fixture, _store, authority = authority_at_preregistration(tmp_path)
    unresolved = replace(
        fixture.evidence[0],
        raw_p_value=0.40,
        ci_lower=-0.20,
        ci_upper=0.05,
    )

    decision = authority.consume_promotion((unresolved,))

    assert decision.selected_candidate_id == "incumbent"
    assert decision.retained_incumbent is True
    assert decision.comparisons[0].status is PromotionSupportStatus.UNRESOLVED


@pytest.mark.parametrize(
    ("mutation", "reason_code"),
    (
        ({"method_id": "wrong_method"}, "COMPARISON_METHOD_MISMATCH"),
        ({"method_config_digest": "0" * 64}, "COMPARISON_CONFIG_MISMATCH"),
        ({"assumptions": ("different assumption",)}, "COMPARISON_ASSUMPTIONS_MISMATCH"),
    ),
)
def test_promotion_rejects_non_preregistered_evidence(
    tmp_path, mutation, reason_code
) -> None:
    fixture, _store, authority = authority_at_preregistration(tmp_path)
    evidence = replace(fixture.evidence[0], **mutation)

    with pytest.raises(ProtectedEvaluationError) as error:
        authority.consume_promotion((evidence,))

    assert error.value.reason_code == reason_code
    assert authority.state is ProtectedEvaluationState.PROMOTION_CONSUMED


def test_promotion_family_cannot_drop_comparison_after_p_values_are_known(tmp_path) -> None:
    fixture, _store, authority = authority_at_preregistration(
        tmp_path, challenger_count=2
    )

    with pytest.raises(ProtectedEvaluationError) as error:
        authority.consume_promotion(fixture.evidence[:1])

    assert error.value.reason_code == "HYPOTHESIS_FAMILY_MISMATCH"


def test_promotion_access_is_irreversibly_consumed_before_validation(tmp_path) -> None:
    fixture, store, authority = authority_at_preregistration(tmp_path)
    wrong_method = replace(fixture.evidence[0], method_id="post_hoc_replacement")

    with pytest.raises(ProtectedEvaluationError, match="COMPARISON_METHOD_MISMATCH"):
        authority.consume_promotion((wrong_method,))

    assert authority.state is ProtectedEvaluationState.PROMOTION_CONSUMED
    assert [receipt.kind for receipt in store.receipts] == [
        ReceiptKind.PREREGISTRATION,
        ReceiptKind.PROMOTION_ACCESS,
        ReceiptKind.PROMOTION_EVIDENCE_REJECTED,
    ]
    with pytest.raises(ProtectedEvaluationError, match="INVALID_PROTECTED_TRANSITION"):
        authority.consume_promotion(fixture.evidence)


def test_successful_promotion_is_also_one_shot(tmp_path) -> None:
    fixture, _store, authority = authority_at_preregistration(tmp_path)
    authority.consume_promotion(fixture.evidence)

    with pytest.raises(ProtectedEvaluationError, match="INVALID_PROTECTED_TRANSITION"):
        authority.consume_promotion(fixture.evidence)
