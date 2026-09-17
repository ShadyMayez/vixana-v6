"""WP3 artefact tests for typed terminal selection and confirmation failure."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.brain.v5.confirmation_outcomes import (
    ConfirmationFailedError,
    ConfirmationFailureOutcome,
    ConfirmationFailureReceipt,
)
from backend.brain.v5.finalist_selection import (
    FinalistCandidate,
    FinalistSelectionStatus,
    MetricResult,
    ResourceProfile,
    select_finalist,
)
from backend.governance.custody import issue_confirmation_receipt, issue_study_authorization
from backend.governance.signer import provision_signing_material  # noqa: F401
from backend.governance.signer import KEY_PATH_ENV, TRUSTED_KEYS_PATH_ENV, verify_payload


def _candidate(*, score: float, stage5a_status: str = "PASS") -> FinalistCandidate:
    return FinalistCandidate(
        candidate_id="cand_wp3",
        candidate_hash="a" * 64,
        primary_metric=MetricResult("balanced_accuracy", score, (score - 0.01, score, score + 0.01)),
        calibration_error=0.01,
        resource_profile=ResourceProfile(wall_seconds=1.0),
        complexity_proxy=1,
        stage5a_status=stage5a_status,
    )


def _partition(size: int, offset: int):
    import pandas as pd

    return pd.DataFrame(
        {
            "_row_id": [f"row_{offset + index}" for index in range(size)],
            "feature": list(range(offset, offset + size)),
            "target": [(offset + index) % 2 for index in range(size)],
        }
    )


@pytest.fixture
def signing_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(KEY_PATH_ENV, str(tmp_path / "wp3.key"))
    monkeypatch.setenv(TRUSTED_KEYS_PATH_ENV, str(tmp_path / "wp3-trusted.json"))
    # ⛔ THE FIXTURE PROVISIONS; THE MINT NO LONGER DOES. Before df0c338 these tests
    # relied on the first mint generating a key and self-registering it — the exact
    # bootstrap that made the trust registry a list rather than an anchor. The test
    # environment's owner is this fixture, and it provisions once, explicitly.
    provision_signing_material()


def _authorization():
    return issue_study_authorization(
        study_digest="a" * 64,
        search_partition=_partition(8, 0),
        confirmation_partition=_partition(3, 100),
        terminal_partition=_partition(2, 200),
        benchmark_protocol_digest="b" * 64,
        immutable_lineage_digest="c" * 64,
    )


def test_n1_zero_qualifying_candidates_returns_typed_no_promotion() -> None:
    result = select_finalist([_candidate(score=0.9, stage5a_status="DRIFT_DETECTED")])

    assert result.outcome is FinalistSelectionStatus.NO_PROMOTION


def test_n2_qualifying_candidate_returns_typed_promoted() -> None:
    result = select_finalist([_candidate(score=0.9)])

    assert result.outcome is FinalistSelectionStatus.PROMOTED
    assert result.winner_id == "cand_wp3"


@pytest.mark.parametrize("outcome", [ConfirmationFailureOutcome.FAIL, ConfirmationFailureOutcome.INCONCLUSIVE])
def test_n3_confirmation_failed_error_carries_failure_outcome_and_reason(outcome) -> None:
    error = ConfirmationFailedError(outcome, "CONFIRMATION_TERMINATED")

    assert error.outcome is outcome
    assert error.reason_code == "CONFIRMATION_TERMINATED"


def test_n4_confirmation_failure_receipt_refuses_pass(signing_environment: None) -> None:
    passed = issue_confirmation_receipt(_authorization(), outcome="PASS")

    with pytest.raises(ValueError, match="FAIL or INCONCLUSIVE"):
        ConfirmationFailureReceipt.issue(
            passed,
            outcome="PASS",
            reason_code="CONFIRMATION_TERMINATED",
        )


def test_n5_failure_receipt_is_signed_and_verifies_against_trusted_registry(
    signing_environment: None,
) -> None:
    source = issue_confirmation_receipt(_authorization(), outcome="FAIL")
    receipt = ConfirmationFailureReceipt.issue(
        source,
        outcome="FAIL",
        reason_code="CONFIRMATION_FLOOR_NOT_MET",
    )

    assert verify_payload(dict(receipt.payload), receipt.signed_payload).reason_code == "VERIFIED"
    assert receipt.payload["confirmation_receipt_id"] == source.receipt_id


def test_n6_tampered_failure_receipt_does_not_verify(signing_environment: None) -> None:
    source = issue_confirmation_receipt(_authorization(), outcome="INCONCLUSIVE")
    receipt = ConfirmationFailureReceipt.issue(
        source,
        outcome="INCONCLUSIVE",
        reason_code="CONFIRMATION_UNCOMPUTABLE",
    )
    tampered = dict(receipt.payload, reason_code="ATTACKER_CHANGED_REASON")

    assert not verify_payload(tampered, receipt.signed_payload)


def test_n7_target_modules_do_not_reference_budget_stop_state() -> None:
    target_modules = (
        Path("backend/brain/v5/finalist_selection.py"),
        Path("backend/brain/v5/confirmation_outcomes.py"),
    )

    assert all("S_STOP_" + "BUDGET" not in path.read_text(encoding="utf-8") for path in target_modules)
