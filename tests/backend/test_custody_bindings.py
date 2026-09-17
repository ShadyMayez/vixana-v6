"""Clause-26 binding custody tests (B1-B11)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from backend.governance.custody import (
    CustodyValidationError,
    PartitionReservedError,
    bind_finalist,
    bind_terminal_artifact,
    issue_confirmation_receipt,
    issue_study_authorization,
)
from backend.governance.signer import (KEY_PATH_ENV, TRUSTED_KEYS_PATH_ENV,
                                       SignedPayload, provision_signing_material)


def _digest(nibble: str) -> str:
    return nibble * 64


def _partition(size: int, offset: int) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "_row_id": [f"row_{offset + index}" for index in range(size)],
            "feature": list(range(offset, offset + size)),
            "target": [(offset + index) % 2 for index in range(size)],
        }
    )


@pytest.fixture
def signing_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(KEY_PATH_ENV, str(tmp_path / "custody.key"))
    monkeypatch.setenv(TRUSTED_KEYS_PATH_ENV, str(tmp_path / "custody-trusted.json"))
    # ⛔ THE FIXTURE PROVISIONS; THE MINT NO LONGER DOES. Before df0c338 these tests
    # relied on the first mint generating a key and self-registering it — the exact
    # bootstrap that made the trust registry a list rather than an anchor. The test
    # environment's owner is this fixture, and it provisions once, explicitly.
    provision_signing_material()


def _issue(study_nibble: str):
    partitions = (_partition(8, 0), _partition(3, 100), _partition(2, 200))
    return issue_study_authorization(
        study_digest=_digest(study_nibble),
        search_partition=partitions[0],
        confirmation_partition=partitions[1],
        terminal_partition=partitions[2],
        benchmark_protocol_digest=_digest("b"),
        immutable_lineage_digest=_digest("c"),
    )


def test_b1_bind_finalist_succeeds_once(signing_environment: None) -> None:
    binding = bind_finalist(_issue("1"), finalist_recipe_digest=_digest("d"))

    assert binding.binding_id.startswith("bind_")
    assert binding.payload["finalist_recipe_digest"] == _digest("d")


def test_b2_identical_finalist_retry_returns_stored_binding(signing_environment: None) -> None:
    authorization = _issue("2")
    first = bind_finalist(authorization, finalist_recipe_digest=_digest("d"))
    retry = bind_finalist(authorization, finalist_recipe_digest=_digest("d"))

    assert retry is first


def test_b3_distinct_second_finalist_binding_fails_closed(signing_environment: None) -> None:
    authorization = _issue("3")
    bind_finalist(authorization, finalist_recipe_digest=_digest("d"))

    with pytest.raises(PartitionReservedError, match="binding already exists"):
        bind_finalist(authorization, finalist_recipe_digest=_digest("e"))


def test_b4_terminal_binding_succeeds_with_pass_receipt(signing_environment: None) -> None:
    authorization = _issue("4")
    receipt = issue_confirmation_receipt(authorization, outcome="PASS")

    binding = bind_terminal_artifact(
        authorization,
        confirmation_receipt=receipt,
        artifact_digest=_digest("f"),
    )

    assert binding.binding_id.startswith("bind_")
    assert binding.payload["artifact_digest"] == _digest("f")


def test_b5_terminal_binding_refuses_fail(signing_environment: None) -> None:
    authorization = _issue("5")
    receipt = issue_confirmation_receipt(authorization, outcome="FAIL")

    with pytest.raises(CustodyValidationError, match="FAIL"):
        bind_terminal_artifact(authorization, confirmation_receipt=receipt, artifact_digest=_digest("f"))


def test_b6_terminal_binding_refuses_inconclusive(signing_environment: None) -> None:
    authorization = _issue("6")
    receipt = issue_confirmation_receipt(authorization, outcome="INCONCLUSIVE")

    with pytest.raises(CustodyValidationError, match="INCONCLUSIVE"):
        bind_terminal_artifact(authorization, confirmation_receipt=receipt, artifact_digest=_digest("f"))


def test_b7_unrecognised_outcome_fails_closed_before_receipt_can_be_signed(
    signing_environment: None,
) -> None:
    with pytest.raises(CustodyValidationError, match="outcome"):
        issue_confirmation_receipt(_issue("7"), outcome="MAYBE")


def test_b8_absent_receipt_fails_closed(signing_environment: None) -> None:
    with pytest.raises(CustodyValidationError, match="absent"):
        bind_terminal_artifact(_issue("8"), confirmation_receipt=None, artifact_digest=_digest("f"))


def test_b9_receipt_failing_signature_verification_is_refused(signing_environment: None) -> None:
    authorization = _issue("9")
    receipt = issue_confirmation_receipt(authorization, outcome="PASS")
    object.__setattr__(
        receipt,
        "_signed_payload",
        SignedPayload(
            receipt.signed_payload.schema_name,
            receipt.signed_payload.canonical_bytes,
            b"not-a-valid-ed25519-signature",
            receipt.signed_payload.evaluator_key_id,
        ),
    )

    with pytest.raises(CustodyValidationError, match="verification failed"):
        bind_terminal_artifact(authorization, confirmation_receipt=receipt, artifact_digest=_digest("f"))


def test_b10_terminal_retry_is_idempotent_and_distinct_retry_fails_closed(
    signing_environment: None,
) -> None:
    authorization = _issue("a")
    receipt = issue_confirmation_receipt(authorization, outcome="PASS")
    first = bind_terminal_artifact(
        authorization,
        confirmation_receipt=receipt,
        artifact_digest=_digest("f"),
    )
    retry = bind_terminal_artifact(
        authorization,
        confirmation_receipt=receipt,
        artifact_digest=_digest("f"),
    )

    assert retry is first
    with pytest.raises(PartitionReservedError, match="binding already exists"):
        bind_terminal_artifact(
            authorization,
            confirmation_receipt=receipt,
            artifact_digest=_digest("e"),
        )


def test_b11_authorization_uses_manifest_partition_sizes(signing_environment: None) -> None:
    partitions = (_partition(7, 1_000), _partition(4, 2_000), _partition(3, 3_000))
    manifest = {"search_rows": 7, "confirmation_rows": 4, "terminal_rows": 3}

    authorization = issue_study_authorization(
        study_digest=_digest("b"),
        search_partition=partitions[0],
        confirmation_partition=partitions[1],
        terminal_partition=partitions[2],
        benchmark_protocol_digest=_digest("c"),
        immutable_lineage_digest=_digest("d"),
        manifest=manifest,
    )

    commitments = authorization.payload["partition_commitments"]
    assert commitments["search_rows"] == 7
    assert commitments["confirmation_rows"] == 4
    assert commitments["terminal_rows"] == 3
