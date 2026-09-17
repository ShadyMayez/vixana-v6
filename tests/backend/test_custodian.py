"""Custodian S1-S7 acceptance tests."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from backend.governance.custody import (
    CustodyValidationError,
    PartitionReservedError,
    consume_partition,
    issue_study_authorization,
    reserve_partition,
)
from backend.governance.signer import (KEY_PATH_ENV, TRUSTED_KEYS_PATH_ENV,
                                       SignedPayload, provision_signing_material)


def _digest(nibble: str) -> str:
    return nibble * 64


def _partition(size: int, offset: int, *, label_prefix: str = "row") -> pd.DataFrame:
    return pd.DataFrame(
        {
            "_row_id": [f"{label_prefix}_{offset + index}" for index in range(size)],
            "feature": list(range(offset, offset + size)),
            "target": [(offset + index) % 2 for index in range(size)],
        }
    )


def _partitions(offset: int = 0) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    return (
        _partition(1780, offset),
        _partition(445, offset + 10_000),
        _partition(556, offset + 20_000),
    )


@pytest.fixture
def signing_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(KEY_PATH_ENV, str(tmp_path / "custodian.key"))
    monkeypatch.setenv(TRUSTED_KEYS_PATH_ENV, str(tmp_path / "custodian-trusted.json"))
    # ⛔ THE FIXTURE PROVISIONS; THE MINT NO LONGER DOES. Before df0c338 these tests
    # relied on the first mint generating a key and self-registering it — the exact
    # bootstrap that made the trust registry a list rather than an anchor. The test
    # environment's owner is this fixture, and it provisions once, explicitly.
    provision_signing_material()


def _issue(study_nibble: str, partitions: tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]):
    return issue_study_authorization(
        study_digest=_digest(study_nibble),
        search_partition=partitions[0],
        confirmation_partition=partitions[1],
        terminal_partition=partitions[2],
        benchmark_protocol_digest=_digest("b"),
        immutable_lineage_digest=_digest("c"),
    )


def test_s1_legitimate_issue_reserve_consume_cycle(signing_environment: None) -> None:
    partitions = _partitions()
    authorization = _issue("1", partitions)
    reservation = reserve_partition(authorization, event_type="CONFIRMATION_EVAL", partition=partitions[1])
    consumed = consume_partition(reservation)

    assert authorization.authorization_id.startswith("auth_")
    assert reservation.lifecycle_state == "RESERVED"
    assert consumed.lifecycle_state == "CONSUMED_PROTECTED"


def test_production_v5_path_can_obtain_a_protected_reservation(
    signing_environment: None, tmp_path: Path
) -> None:
    """The real V5 entry point reaches the custodian without changing its defaults."""
    from unittest.mock import MagicMock

    from backend.brain.v4.ollama_brain import OllamaBrain
    from backend.brain.v5.v5_pipeline import V5Pipeline

    partitions = _partitions(25_000)
    pipeline = V5Pipeline(MagicMock(spec=OllamaBrain), run_dir=str(tmp_path), config={
        "custody_protected_reservation": {
            "authorization": {
                "study_digest": _digest("a"),
                "search_partition": partitions[0],
                "confirmation_partition": partitions[1],
                "terminal_partition": partitions[2],
                "benchmark_protocol_digest": _digest("b"),
                "immutable_lineage_digest": _digest("c"),
            },
            "event_type": "CONFIRMATION_EVAL",
            "partition": partitions[1],
        }
    })

    # Stop at the governed partition seam after the production custody call.
    from backend.brain.v5 import v5_pipeline

    class _StopAfterCustody(RuntimeError):
        pass

    original = v5_pipeline.generate_three_way_split

    def stop_after_custody(*args, **kwargs):
        raise _StopAfterCustody

    v5_pipeline.generate_three_way_split = stop_after_custody
    try:
        with pytest.raises(_StopAfterCustody):
            pipeline.run(_partition(20, 500_000), "target")
    finally:
        v5_pipeline.generate_three_way_split = original

    assert pipeline.protected_partition_reservation.lifecycle_state == "RESERVED"


def test_s2_forged_authorization_signature_is_rejected(signing_environment: None) -> None:
    partitions = _partitions(30_000)
    authorization = _issue("2", partitions)
    forged = SignedPayload(
        authorization.signed_payload.schema_name,
        authorization.signed_payload.canonical_bytes,
        b"not-a-valid-ed25519-signature",
        authorization.signed_payload.evaluator_key_id,
    )
    object.__setattr__(authorization, "_signed_payload", forged)

    with pytest.raises(CustodyValidationError, match="authorization verification failed"):
        reserve_partition(authorization, event_type="CONFIRMATION_EVAL", partition=partitions[1])


def test_s3_duplicate_study_event_reservation_is_rejected(signing_environment: None) -> None:
    partitions = _partitions(60_000)
    authorization = _issue("3", partitions)
    reserve_partition(authorization, event_type="CONFIRMATION_EVAL", partition=partitions[1])

    with pytest.raises(PartitionReservedError):
        reserve_partition(authorization, event_type="CONFIRMATION_EVAL", partition=partitions[1])


def test_s4_second_active_reservation_for_study_is_rejected(signing_environment: None) -> None:
    partitions = _partitions(90_000)
    authorization = _issue("4", partitions)
    reserve_partition(authorization, event_type="CONFIRMATION_EVAL", partition=partitions[1])

    with pytest.raises(PartitionReservedError):
        reserve_partition(authorization, event_type="TERMINAL_EVAL", partition=partitions[2])


def test_s5_consumed_content_cannot_be_relabelled_for_another_study(signing_environment: None) -> None:
    partitions = _partitions(120_000)
    first_authorization = _issue("5", partitions)
    consumed = consume_partition(
        reserve_partition(first_authorization, event_type="CONFIRMATION_EVAL", partition=partitions[1])
    )
    assert consumed.lifecycle_state == "CONSUMED_PROTECTED"

    relabelled_confirmation = partitions[1].copy()
    relabelled_confirmation["_row_id"] = [f"new_label_{index}" for index in relabelled_confirmation.index]
    relabelled_partitions = (partitions[0], relabelled_confirmation, partitions[2])
    second_authorization = _issue("6", relabelled_partitions)

    with pytest.raises(PartitionReservedError, match="row-content hash"):
        reserve_partition(
            second_authorization,
            event_type="CONFIRMATION_EVAL",
            partition=relabelled_confirmation,
        )


def test_s6_unknown_event_type_fails_closed(signing_environment: None) -> None:
    partitions = _partitions(150_000)
    authorization = _issue("7", partitions)

    with pytest.raises(CustodyValidationError, match="event_type"):
        reserve_partition(authorization, event_type="SEARCH", partition=partitions[0])


@pytest.mark.parametrize("timestamp", [1_786_000_000.123, 1_786_000_000, 1_786_000_000_000_000_000])
def test_s7_non_millisecond_issue_timestamps_are_rejected(signing_environment: None, timestamp: int | float) -> None:
    with pytest.raises(CustodyValidationError, match="issued_timestamp"):
        issue_study_authorization(
            study_digest=_digest("8"),
            search_partition=pd.DataFrame(),
            confirmation_partition=pd.DataFrame(),
            terminal_partition=pd.DataFrame(),
            benchmark_protocol_digest=_digest("b"),
            immutable_lineage_digest=_digest("c"),
            issued_timestamp=timestamp,
        )
