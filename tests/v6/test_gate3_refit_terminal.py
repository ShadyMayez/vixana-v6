from __future__ import annotations

from dataclasses import fields, replace

import pytest

from backend.automl.v6.contracts import CompletionState
from backend.automl.v6.lineage import RowSetIdentity
from backend.automl.v6.preregistration import RefitRecoveryPolicy
from backend.automl.v6.protected_evaluation import (
    ProtectedEvaluationAuthority,
    ProtectedEvaluationError,
    ProtectedEvaluationState,
    RefitRecordStatus,
    ScriptedRefitOutcome,
    ScriptedRefitStatus,
    TerminalReport,
)
from backend.automl.v6.receipts import ReceiptKind
from tests.v6.gate3_fixtures import digest, make_gate3_fixture, receipt_store


def authority_at_refit_lock(tmp_path, *, recovery_policy=RefitRecoveryPolicy.RETAIN_PREFIT_ARTIFACT):
    fixture = make_gate3_fixture(tmp_path, recovery_policy=recovery_policy)
    store = receipt_store(tmp_path, fixture)
    authority = ProtectedEvaluationAuthority(
        run_id=fixture.request.run_id,
        receipt_store=store,
        authorization_decision_id="decision_gate3_refit_tests",
    )
    authority.preregister(fixture.preregistration, fixture.shortlist)
    authority.consume_promotion(fixture.evidence)
    locked = authority.lock_refit()
    return fixture, store, authority, locked


def authority_at_frozen_artifact(tmp_path):
    fixture, store, authority, _locked = authority_at_refit_lock(tmp_path)
    authority.record_refit(fixture.request.refit_outcome)
    freeze = authority.freeze_artifact(fixture.refit_artifact)
    return fixture, store, authority, freeze


@pytest.mark.parametrize(
    ("mutation", "reason_code"),
    (
        ({"candidate_id": "incumbent"}, "REFIT_CANDIDATE_MUTATED"),
        ({"recipe_digest": "0" * 64}, "REFIT_RECIPE_MUTATED"),
        (
            {"training_rows": RowSetIdentity.from_rows(("s1", "s2", "t1"))},
            "REFIT_MEMBERSHIP_MISMATCH",
        ),
    ),
)
def test_locked_refit_rejects_candidate_recipe_or_membership_mutation(
    tmp_path, mutation, reason_code
) -> None:
    fixture, _store, authority, _locked = authority_at_refit_lock(tmp_path)
    outcome = replace(fixture.request.refit_outcome, **mutation)

    with pytest.raises(ProtectedEvaluationError) as error:
        authority.record_refit(outcome)

    assert error.value.reason_code == reason_code
    assert authority.state is ProtectedEvaluationState.REFIT_LOCKED


def test_locked_refit_membership_is_exact_search_plus_promotion(tmp_path) -> None:
    fixture, _store, authority, locked = authority_at_refit_lock(tmp_path)
    search = fixture.preregistration.partition(
        fixture.preregistration.partitions[0].scope
    ).rows
    promotion = fixture.preregistration.partitions[1].rows

    assert locked.permitted_training_rows == RowSetIdentity.from_rows(
        (*search.row_ids, *promotion.row_ids)
    )
    assert not (
        set(locked.permitted_training_rows.row_ids)
        & set(fixture.preregistration.partitions[2].rows.row_ids)
    )


def test_completed_refit_records_exact_semantic_artifact(tmp_path) -> None:
    fixture, _store, authority, _locked = authority_at_refit_lock(tmp_path)

    record = authority.record_refit(fixture.request.refit_outcome)

    assert record.status is RefitRecordStatus.COMPLETED
    assert record.artifact_digest == fixture.refit_artifact.digest
    assert record.completion_state is CompletionState.COMPLETED


def test_declared_refit_recovery_retains_only_committed_search_artifact(tmp_path) -> None:
    fixture, _store, authority, locked = authority_at_refit_lock(tmp_path)
    failed = ScriptedRefitOutcome(
        status=ScriptedRefitStatus.FAILED,
        candidate_id=locked.selected_candidate_id,
        recipe_digest=locked.recipe_digest,
        training_rows=locked.permitted_training_rows,
        artifact=None,
        reason_code="SCRIPTED_RESOURCE_FAILURE",
    )
    recovery = next(
        artifact
        for artifact in fixture.prefit_artifacts
        if artifact.candidate_id == locked.selected_candidate_id
    )

    record = authority.record_refit(failed, recovery_artifact=recovery)

    assert record.status is RefitRecordStatus.RECOVERED_PREFIT
    assert record.completion_state is CompletionState.COMPLETED_DEGRADED
    assert record.artifact_digest == recovery.digest


def test_uncommitted_recovery_artifact_is_rejected(tmp_path) -> None:
    fixture, _store, authority, locked = authority_at_refit_lock(tmp_path)
    failed = ScriptedRefitOutcome(
        status=ScriptedRefitStatus.FAILED,
        candidate_id=locked.selected_candidate_id,
        recipe_digest=locked.recipe_digest,
        training_rows=locked.permitted_training_rows,
        artifact=None,
        reason_code="SCRIPTED_RESOURCE_FAILURE",
    )
    recovery = replace(
        next(
            artifact
            for artifact in fixture.prefit_artifacts
            if artifact.candidate_id == locked.selected_candidate_id
        ),
        configuration_digest=digest("post-hoc-recovery-configuration"),
    )

    with pytest.raises(ProtectedEvaluationError, match="RECOVERY_ARTIFACT_MISMATCH"):
        authority.record_refit(failed, recovery_artifact=recovery)


def test_failed_refit_without_declared_recovery_cannot_freeze(tmp_path) -> None:
    fixture, _store, authority, locked = authority_at_refit_lock(
        tmp_path,
        recovery_policy=RefitRecoveryPolicy.FAIL_FINALIZATION,
    )
    failed = ScriptedRefitOutcome(
        status=ScriptedRefitStatus.FAILED,
        candidate_id=locked.selected_candidate_id,
        recipe_digest=locked.recipe_digest,
        training_rows=locked.permitted_training_rows,
        artifact=None,
        reason_code="SCRIPTED_RESOURCE_FAILURE",
    )

    record = authority.record_refit(failed)

    assert record.completion_state is CompletionState.INCOMPLETE_FINALIZATION
    with pytest.raises(ProtectedEvaluationError, match="NO_FREEZABLE_ARTIFACT"):
        authority.freeze_artifact(fixture.refit_artifact)


def test_artifact_digest_binds_full_semantic_bundle(tmp_path) -> None:
    fixture = make_gate3_fixture(tmp_path)
    original = fixture.refit_artifact
    mutations = (
        replace(original, preprocessing_state_digests=(digest("other-preprocessing"),)),
        replace(original, ensemble_weights=(("other-member", 1.0),)),
        replace(original, calibration_state_digest=digest("other-calibration")),
        replace(original, feature_schema_digest=digest("other-schema")),
        replace(original, class_order=("yes", "no")),
        replace(original, fit_lineage_digests=(digest("other-lineage"),)),
        replace(original, configuration_digest=digest("other-configuration")),
    )

    assert all(mutated.digest != original.digest for mutated in mutations)


def test_artifact_cannot_mutate_between_refit_record_and_freeze(tmp_path) -> None:
    fixture, _store, authority, _locked = authority_at_refit_lock(tmp_path)
    authority.record_refit(fixture.request.refit_outcome)
    mutated = replace(
        fixture.refit_artifact,
        configuration_digest=digest("mutated-before-freeze"),
    )

    with pytest.raises(ProtectedEvaluationError, match="ARTIFACT_MUTATED_BEFORE_FREEZE"):
        authority.freeze_artifact(mutated)


def test_terminal_access_requires_artifact_freeze_and_does_not_consume_early(tmp_path) -> None:
    fixture, store, authority, _locked = authority_at_refit_lock(tmp_path)
    authority.record_refit(fixture.request.refit_outcome)

    with pytest.raises(ProtectedEvaluationError, match="INVALID_PROTECTED_TRANSITION"):
        authority.consume_terminal(fixture.request.terminal_evidence)

    assert ReceiptKind.TERMINAL_ACCESS not in [receipt.kind for receipt in store.receipts]


def test_terminal_access_is_irreversible_when_evidence_is_wrong(tmp_path) -> None:
    fixture, store, authority, _freeze = authority_at_frozen_artifact(tmp_path)
    wrong = replace(
        fixture.request.terminal_evidence,
        metric_digest=digest("wrong-terminal-metric"),
    )

    with pytest.raises(ProtectedEvaluationError, match="TERMINAL_METRIC_MISMATCH"):
        authority.consume_terminal(wrong)

    assert authority.state is ProtectedEvaluationState.TERMINAL_CONSUMED
    assert [receipt.kind for receipt in store.receipts][-2:] == [
        ReceiptKind.TERMINAL_ACCESS,
        ReceiptKind.TERMINAL_EVIDENCE_REJECTED,
    ]
    with pytest.raises(ProtectedEvaluationError, match="INVALID_PROTECTED_TRANSITION"):
        authority.consume_terminal(fixture.request.terminal_evidence)


def test_terminal_rejects_wrong_order_for_exact_committed_membership(tmp_path) -> None:
    fixture, _store, authority, _freeze = authority_at_frozen_artifact(tmp_path)
    wrong_order = replace(
        fixture.request.terminal_evidence,
        terminal_ordered_row_digest=digest("wrong-terminal-row-order"),
    )

    with pytest.raises(ProtectedEvaluationError, match="TERMINAL_ROW_ORDER_MISMATCH"):
        authority.consume_terminal(wrong_order)

    assert authority.state is ProtectedEvaluationState.TERMINAL_CONSUMED


@pytest.mark.parametrize(
    ("mutation", "reason_code"),
    (
        ({"artifact_digest": "0" * 64}, "TERMINAL_ARTIFACT_MISMATCH"),
        ({"terminal_partition_digest": "1" * 64}, "TERMINAL_PARTITION_MISMATCH"),
        ({"terminal_row_set_digest": "2" * 64}, "TERMINAL_ROWS_MISMATCH"),
    ),
)
def test_terminal_rejects_wrong_artifact_partition_or_rows(
    tmp_path, mutation, reason_code
) -> None:
    fixture, _store, authority, _freeze = authority_at_frozen_artifact(tmp_path)
    invalid = replace(fixture.request.terminal_evidence, **mutation)

    with pytest.raises(ProtectedEvaluationError) as error:
        authority.consume_terminal(invalid)

    assert error.value.reason_code == reason_code
    assert authority.state is ProtectedEvaluationState.TERMINAL_CONSUMED


def test_terminal_report_is_structurally_reporting_only(tmp_path) -> None:
    fixture, _store, authority, _freeze = authority_at_frozen_artifact(tmp_path)

    report = authority.consume_terminal(fixture.request.terminal_evidence)
    field_names = {field.name for field in fields(TerminalReport)}

    assert report.scientific_evidence is False
    assert report.evidence_scope.value == "TERMINAL"
    assert not field_names.intersection(
        {
            "selected_candidate_id",
            "candidate_ids",
            "recipe_digest",
            "shortlist",
            "refit",
            "promotion_decision",
        }
    )
    assert not hasattr(report, "select")
    assert not hasattr(report, "mutate_shortlist")
