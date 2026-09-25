from __future__ import annotations

from dataclasses import replace

import pytest

from backend.automl.v6.lineage import RowSetIdentity
from backend.automl.v6.preregistration import (
    ComparisonDesignCommitment,
    EffectiveSampleSizeSource,
    OrderedRowIdentity,
    SampleCountSource,
    SampleUnit,
)
from backend.automl.v6.protected_evaluation import (
    ProtectedEvaluationAuthority,
    ProtectedEvaluationError,
    ProtectedEvaluationState,
)
from backend.automl.v6.receipts import ReceiptKind
from tests.v6.gate3_fixtures import digest, make_gate3_fixture, receipt_store


def preregistered_authority(tmp_path, *, preregistration=None):
    fixture = make_gate3_fixture(tmp_path)
    committed = preregistration or fixture.preregistration
    store = receipt_store(tmp_path, fixture)
    authority = ProtectedEvaluationAuthority(
        run_id=fixture.request.run_id,
        receipt_store=store,
        authorization_decision_id="decision_gate3_custody",
    )
    authority.preregister(committed, fixture.shortlist)
    return fixture, committed, store, authority


@pytest.mark.parametrize(
    ("mutation", "reason_code"),
    (
        ({"promotion_partition_digest": "0" * 64}, "PROMOTION_PARTITION_MISMATCH"),
        (
            {"promotion_row_set_digest": RowSetIdentity.from_rows(("x1", "x2", "x3")).digest},
            "PROMOTION_ROWS_MISMATCH",
        ),
        (
            {"promotion_row_set_digest": RowSetIdentity.from_rows(("p1", "p2")).digest},
            "PROMOTION_ROWS_MISMATCH",
        ),
        (
            {
                "promotion_row_set_digest": RowSetIdentity.from_rows(
                    ("p1", "p2", "p3", "p4")
                ).digest
            },
            "PROMOTION_ROWS_MISMATCH",
        ),
        (
            {
                "promotion_ordered_row_digest": OrderedRowIdentity(
                    ("p1", "p2", "p3")
                ).digest
            },
            "PROMOTION_ROW_ORDER_MISMATCH",
        ),
    ),
)
def test_promotion_rejects_wrong_partition_membership_or_order(
    tmp_path, mutation, reason_code
) -> None:
    fixture, _preregistration, _store, authority = preregistered_authority(tmp_path)
    evidence = replace(fixture.evidence[0], **mutation)

    with pytest.raises(ProtectedEvaluationError) as error:
        authority.consume_promotion((evidence,))

    assert error.value.reason_code == reason_code
    assert authority.state is ProtectedEvaluationState.PROMOTION_CONSUMED


def test_canonical_row_contracts_reject_duplicate_membership_and_order() -> None:
    with pytest.raises(ValueError, match="duplicate"):
        RowSetIdentity.from_rows(("p1", "p1", "p2"))
    with pytest.raises(ValueError, match="duplicate"):
        OrderedRowIdentity(("p1", "p1", "p2"))


def test_exact_committed_promotion_rows_and_order_succeed(tmp_path) -> None:
    fixture, preregistration, _store, authority = preregistered_authority(tmp_path)

    decision = authority.consume_promotion(fixture.evidence)
    promotion = preregistration.partition(fixture.preregistration.partitions[1].scope)

    assert decision.promotion_partition_digest == promotion.digest
    assert decision.promotion_row_set_digest == promotion.rows.digest
    assert decision.promotion_ordered_row_digest == promotion.ordered_rows.digest


@pytest.mark.parametrize(
    ("mutation", "reason_code"),
    (
        ({"incumbent_artifact_digest": "0" * 64}, "INCUMBENT_ARTIFACT_MISMATCH"),
        ({"challenger_artifact_digest": "1" * 64}, "CHALLENGER_ARTIFACT_MISMATCH"),
    ),
)
def test_candidate_id_cannot_mask_wrong_or_stale_artifact(
    tmp_path, mutation, reason_code
) -> None:
    fixture, _preregistration, _store, authority = preregistered_authority(tmp_path)
    evidence = replace(fixture.evidence[0], **mutation)

    with pytest.raises(ProtectedEvaluationError) as error:
        authority.consume_promotion((evidence,))

    assert error.value.reason_code == reason_code


def test_swapped_incumbent_and_challenger_artifacts_are_rejected(tmp_path) -> None:
    fixture, _preregistration, _store, authority = preregistered_authority(tmp_path)
    original = fixture.evidence[0]
    swapped = replace(
        original,
        incumbent_artifact_digest=original.challenger_artifact_digest,
        challenger_artifact_digest=original.incumbent_artifact_digest,
    )

    with pytest.raises(ProtectedEvaluationError) as error:
        authority.consume_promotion((swapped,))

    assert error.value.reason_code == "INCUMBENT_ARTIFACT_MISMATCH"


def test_exact_committed_candidate_artifacts_succeed(tmp_path) -> None:
    fixture, preregistration, _store, authority = preregistered_authority(tmp_path)

    decision = authority.consume_promotion(fixture.evidence)

    assert decision.incumbent_artifact_digest == preregistration.candidate(
        "incumbent"
    ).promotion_artifact_digest
    assert dict(decision.challenger_artifact_digests)["challenger_1"] == (
        preregistration.candidate("challenger_1").promotion_artifact_digest
    )


@pytest.mark.parametrize(
    ("mutation", "reason_code"),
    (
        ({"observed_sample_count": 2}, "SAMPLE_COUNT_MISMATCH"),
        ({"sample_unit": SampleUnit.GROUP_PAIRED}, "SAMPLE_UNIT_MISMATCH"),
        ({"comparison_design_digest": "0" * 64}, "COMPARISON_DESIGN_MISMATCH"),
    ),
)
def test_sample_metadata_must_match_preregistered_design(
    tmp_path, mutation, reason_code
) -> None:
    fixture, _preregistration, _store, authority = preregistered_authority(tmp_path)
    evidence = replace(fixture.evidence[0], **mutation)

    with pytest.raises(ProtectedEvaluationError) as error:
        authority.consume_promotion((evidence,))

    assert error.value.reason_code == reason_code


def external_effective_sample_fixture(tmp_path):
    fixture = make_gate3_fixture(tmp_path)
    design = ComparisonDesignCommitment(
        sample_unit=SampleUnit.INDEPENDENT_UNIT,
        observed_sample_count=2,
        sample_count_source=SampleCountSource.PREREGISTERED_EXTERNAL,
        require_effective_sample_size=True,
        expected_effective_sample_size=None,
        effective_sample_size_source=EffectiveSampleSizeSource.EXTERNAL_EVALUATOR,
    )
    preregistration = replace(fixture.preregistration, comparison_design=design)
    evidence = replace(
        fixture.evidence[0],
        comparison_design_digest=design.digest,
        sample_unit=design.sample_unit,
        observed_sample_count=design.observed_sample_count,
    )
    store = receipt_store(tmp_path, fixture)
    authority = ProtectedEvaluationAuthority(
        run_id=fixture.request.run_id,
        receipt_store=store,
        authorization_decision_id="decision_gate3_external_sample",
    )
    authority.preregister(preregistration, fixture.shortlist)
    return fixture, preregistration, evidence, authority


def test_required_external_effective_sample_size_cannot_be_missing(tmp_path) -> None:
    _fixture, _preregistration, evidence, authority = external_effective_sample_fixture(
        tmp_path
    )

    with pytest.raises(ProtectedEvaluationError) as error:
        authority.consume_promotion((evidence,))

    assert error.value.reason_code == "EFFECTIVE_SAMPLE_SIZE_REQUIRED"


def test_external_effective_sample_size_is_accepted_only_as_supplied_evidence(tmp_path) -> None:
    _fixture, _preregistration, evidence, authority = external_effective_sample_fixture(
        tmp_path
    )
    supplied = replace(
        evidence,
        effective_sample_size=1.75,
        effective_sample_size_source=EffectiveSampleSizeSource.EXTERNAL_EVALUATOR,
    )

    decision = authority.consume_promotion((supplied,))

    assert supplied.effective_sample_size == 1.75
    assert dict(decision.comparison_evidence_digests)[supplied.comparison_id] == supplied.digest


def test_custody_failure_consumes_access_and_refuses_replacement(tmp_path) -> None:
    fixture, _preregistration, store, authority = preregistered_authority(tmp_path)
    wrong_rows = replace(
        fixture.evidence[0],
        promotion_row_set_digest=digest("same-size-but-wrong-promotion-rows"),
    )

    with pytest.raises(ProtectedEvaluationError, match="PROMOTION_ROWS_MISMATCH"):
        authority.consume_promotion((wrong_rows,))

    assert [receipt.kind for receipt in store.receipts][-2:] == [
        ReceiptKind.PROMOTION_ACCESS,
        ReceiptKind.PROMOTION_EVIDENCE_REJECTED,
    ]
    with pytest.raises(ProtectedEvaluationError, match="INVALID_PROTECTED_TRANSITION"):
        authority.consume_promotion(fixture.evidence)


def test_hypothesis_family_identity_binds_rows_artifacts_and_design(tmp_path) -> None:
    fixture = make_gate3_fixture(tmp_path)
    preregistration = fixture.preregistration
    original_digest = preregistration.hypothesis_family_digest
    challenger = preregistration.candidate("challenger_1")
    changed_artifact = replace(
        challenger,
        promotion_artifact_digest=digest("another-frozen-artifact"),
    )
    changed_candidates = tuple(
        changed_artifact if candidate.candidate_id == "challenger_1" else candidate
        for candidate in preregistration.candidates
    )
    changed_design = ComparisonDesignCommitment(
        sample_unit=SampleUnit.INDEPENDENT_UNIT,
        observed_sample_count=2,
        sample_count_source=SampleCountSource.PREREGISTERED_EXTERNAL,
        require_effective_sample_size=False,
        expected_effective_sample_size=None,
        effective_sample_size_source=EffectiveSampleSizeSource.NOT_APPLICABLE,
    )

    assert replace(
        preregistration, candidates=changed_candidates
    ).hypothesis_family_digest != original_digest
    assert replace(
        preregistration, comparison_design=changed_design
    ).hypothesis_family_digest != original_digest
