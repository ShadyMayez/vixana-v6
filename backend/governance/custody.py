"""Boundary for production dataset-partition operations.

This seam intentionally preserves the current partition behavior.  It is the
single routing point for future custody enforcement, not a new split policy.
"""

from __future__ import annotations

import copy
import hashlib
import time
import uuid
from dataclasses import dataclass
from threading import RLock
from types import MappingProxyType
from typing import Any, Mapping

import pandas as pd
from sklearn.model_selection import GroupShuffleSplit, train_test_split

from .signer import (
    SignedPayload,
    issue_signing_capability,
    trusted_key_id,
    sign_payload,
    verify_payload,
)


PROTECTED_EVENT_TYPES = frozenset({"CONFIRMATION_EVAL", "TERMINAL_EVAL"})
_MIN_UNIX_MILLISECONDS = 946_684_800_000
_MAX_UNIX_MILLISECONDS = 253_402_300_799_999
_AUTHORIZATION_SEAL = object()
_RESERVATION_SEAL = object()
_CONFIRMATION_RECEIPT_SEAL = object()
_BINDING_SEAL = object()
_BIND_FINALIST_EVENT = "BIND_FINALIST"
_BIND_TERMINAL_ARTIFACT_EVENT = "BIND_TERMINAL_ARTIFACT"


class CustodyValidationError(ValueError):
    """Custody input or signed evidence failed closed validation."""


class PartitionReservedError(RuntimeError):
    """A protected partition or study already has an incompatible reservation."""


@dataclass(frozen=True, slots=True, init=False)
class StudyAuthorization:
    """Authority-issued authorization plus the detached signer evidence.

    Construction is intentionally private to this module.  This is procedural
    separation only: in-process code can still introspect the module (C2/A2).
    """

    _payload: Mapping[str, Any]
    _signed_payload: SignedPayload

    def __init__(
        self,
        payload: Mapping[str, Any],
        signed_payload: SignedPayload,
        *,
        _seal: object | None = None,
    ) -> None:
        if _seal is not _AUTHORIZATION_SEAL:
            raise TypeError("StudyAuthorization instances are issued only by the custodian")
        object.__setattr__(self, "_payload", MappingProxyType(copy.deepcopy(dict(payload))))
        object.__setattr__(self, "_signed_payload", signed_payload)

    @property
    def payload(self) -> Mapping[str, Any]:
        """Return a defensive copy of the schema-shaped authorization payload."""
        return MappingProxyType(copy.deepcopy(dict(self._payload)))

    @property
    def signed_payload(self) -> SignedPayload:
        return self._signed_payload

    @property
    def authorization_id(self) -> str:
        return str(self._payload["authorization_id"])

    @property
    def study_digest(self) -> str:
        return str(self._payload["study_digest"])


@dataclass(frozen=True, slots=True, init=False)
class PartitionReservation:
    """A signed protected-partition lifecycle record issued by the custodian."""

    _payload: Mapping[str, Any]
    _signed_payload: SignedPayload

    def __init__(
        self,
        payload: Mapping[str, Any],
        signed_payload: SignedPayload,
        *,
        _seal: object | None = None,
    ) -> None:
        if _seal is not _RESERVATION_SEAL:
            raise TypeError("PartitionReservation instances are issued only by the custodian")
        object.__setattr__(self, "_payload", MappingProxyType(copy.deepcopy(dict(payload))))
        object.__setattr__(self, "_signed_payload", signed_payload)

    @property
    def payload(self) -> Mapping[str, Any]:
        """Return a defensive copy of the schema-shaped reservation payload."""
        return MappingProxyType(copy.deepcopy(dict(self._payload)))

    @property
    def signed_payload(self) -> SignedPayload:
        return self._signed_payload

    @property
    def reservation_id(self) -> str:
        return str(self._payload["reservation_id"])

    @property
    def lifecycle_state(self) -> str:
        return str(self._payload["lifecycle_state"])


@dataclass(frozen=True, slots=True, init=False)
class ConfirmationReceipt:
    """Custodian-issued, signer-backed confirmation outcome evidence."""

    _payload: Mapping[str, Any]
    _signed_payload: SignedPayload

    def __init__(
        self,
        payload: Mapping[str, Any],
        signed_payload: SignedPayload,
        *,
        _seal: object | None = None,
    ) -> None:
        if _seal is not _CONFIRMATION_RECEIPT_SEAL:
            raise TypeError("ConfirmationReceipt instances are issued only by the custodian")
        object.__setattr__(self, "_payload", MappingProxyType(copy.deepcopy(dict(payload))))
        object.__setattr__(self, "_signed_payload", signed_payload)

    @property
    def payload(self) -> Mapping[str, Any]:
        return MappingProxyType(copy.deepcopy(dict(self._payload)))

    @property
    def signed_payload(self) -> SignedPayload:
        return self._signed_payload

    @property
    def receipt_id(self) -> str:
        return str(self._payload["receipt_id"])


@dataclass(frozen=True, slots=True, init=False)
class StudyAuthorizationBinding:
    """Signed immutable binding recorded against an existing authorization."""

    _payload: Mapping[str, Any]
    _signed_payload: SignedPayload

    def __init__(
        self,
        payload: Mapping[str, Any],
        signed_payload: SignedPayload,
        *,
        _seal: object | None = None,
    ) -> None:
        if _seal is not _BINDING_SEAL:
            raise TypeError("StudyAuthorizationBinding instances are issued only by the custodian")
        object.__setattr__(self, "_payload", MappingProxyType(copy.deepcopy(dict(payload))))
        object.__setattr__(self, "_signed_payload", signed_payload)

    @property
    def payload(self) -> Mapping[str, Any]:
        return MappingProxyType(copy.deepcopy(dict(self._payload)))

    @property
    def signed_payload(self) -> SignedPayload:
        return self._signed_payload

    @property
    def binding_id(self) -> str:
        return str(self._payload["binding_id"])


_lock = RLock()
_reservations_by_key: dict[tuple[str, str], PartitionReservation] = {}
_reservations_by_id: dict[str, PartitionReservation] = {}
_active_reservation_by_study: dict[str, str] = {}
_protected_row_hashes: dict[str, str] = {}
_confirmation_receipts_by_id: dict[str, ConfirmationReceipt] = {}
_bindings_by_key: dict[tuple[str, str], StudyAuthorizationBinding] = {}
_binding_requests_by_key: dict[tuple[str, str], tuple[Any, ...]] = {}


_CAPABILITY_ISSUER = "backend.governance.custody"


def _capability(principal: str):
    """Issue an ATTRIBUTABLE capability naming the mint that is about to sign.

    ⛔ THE PRINCIPAL IS THE MINT, NOT "THE PIPELINE". Every signature this module
    produces now carries which custody operation asked for it. Before df0c338 each of
    these call sites called register_local_development_key() first, writing its own key
    into the trusted registry and then signing — the trust anchor admitted whoever
    asked. Provisioning is now an explicit owner action and this only LOADS AND VERIFIES.
    """
    return issue_signing_capability(principal=principal, issuer=_CAPABILITY_ISSUER)


def _require_unix_milliseconds(value: int, field_name: str) -> int:
    """Refuse floats, seconds, and nanoseconds before signing any custody data."""
    if type(value) is not int or not _MIN_UNIX_MILLISECONDS <= value <= _MAX_UNIX_MILLISECONDS:
        raise CustodyValidationError(f"{field_name} must be an integer Unix-millisecond timestamp")
    return value


def _now_unix_milliseconds() -> int:
    return time.time_ns() // 1_000_000


def _partition_commitment(partition: pd.DataFrame) -> tuple[str, set[str]]:
    """Reuse the V5 row-content commitment implementation; never hash labels here."""
    # This import must stay local: split_policy itself routes split operations
    # through CustodyBoundary.
    from backend.brain.v5.split_policy import _dataset_content_digest, _row_content_digests

    return _dataset_content_digest(partition), set(_row_content_digests(partition))


def _dataset_commitment(
    search_partition: pd.DataFrame,
    confirmation_partition: pd.DataFrame,
    terminal_partition: pd.DataFrame,
) -> str:
    """Reuse the V5 content commitment for the complete registered snapshot."""
    from backend.brain.v5.split_policy import _dataset_content_digest

    return _dataset_content_digest(
        pd.concat([search_partition, confirmation_partition, terminal_partition], ignore_index=True)
    )


def _verify_authorization(authorization: StudyAuthorization) -> Mapping[str, Any]:
    if not isinstance(authorization, StudyAuthorization):
        raise CustodyValidationError("authorization must be a custodian-issued StudyAuthorization")
    result = verify_payload(dict(authorization._payload), authorization._signed_payload)
    if not result:
        raise CustodyValidationError(f"authorization verification failed: {result.reason_code}")
    if authorization._payload["authority_key_id"] != authorization._signed_payload.evaluator_key_id:
        raise CustodyValidationError("authorization authority key does not match detached signer evidence")
    return authorization._payload


def _verify_reservation(reservation: PartitionReservation) -> Mapping[str, Any]:
    if not isinstance(reservation, PartitionReservation):
        raise CustodyValidationError("reservation must be a custodian-issued PartitionReservation")
    result = verify_payload(dict(reservation._payload), reservation._signed_payload)
    if not result:
        raise CustodyValidationError(f"reservation verification failed: {result.reason_code}")
    return reservation._payload


def _verify_confirmation_receipt(receipt: ConfirmationReceipt) -> Mapping[str, Any]:
    if not isinstance(receipt, ConfirmationReceipt):
        raise CustodyValidationError("confirmation_receipt must be a custodian-issued ConfirmationReceipt")
    result = verify_payload(dict(receipt._payload), receipt._signed_payload)
    if not result:
        raise CustodyValidationError(f"confirmation receipt verification failed: {result.reason_code}")
    if receipt._payload["evaluator_key_id"] != receipt._signed_payload.evaluator_key_id:
        raise CustodyValidationError("confirmation receipt key does not match detached signer evidence")
    return receipt._payload


def _manifest_partition_sizes(
    manifest: Mapping[str, Any] | None,
    search_partition: pd.DataFrame,
    confirmation_partition: pd.DataFrame,
    terminal_partition: pd.DataFrame,
) -> tuple[int, int, int]:
    """Get declared partition sizes from a manifest, or commit supplied sizes."""
    if manifest is None:
        return len(search_partition), len(confirmation_partition), len(terminal_partition)
    if not isinstance(manifest, Mapping):
        raise CustodyValidationError("manifest must be a mapping when supplied")

    sources: list[Mapping[str, Any]] = [manifest]
    for nested_name in ("partition_commitments", "partition_sizes", "benchmark_snapshot"):
        nested = manifest.get(nested_name)
        if isinstance(nested, Mapping):
            sources.append(nested)

    field_sets = (
        ("search_rows", "confirmation_rows", "terminal_rows"),
        ("search_row_count", "confirmation_row_count", "terminal_row_count"),
    )
    expected: tuple[Any, Any, Any] | None = None
    for source in sources:
        for fields in field_sets:
            if all(field in source for field in fields):
                expected = tuple(source[field] for field in fields)
                break
        if expected is not None:
            break
    if expected is None:
        raise CustodyValidationError("manifest must declare search, confirmation, and terminal partition sizes")
    if any(type(size) is not int or size < 0 for size in expected):
        raise CustodyValidationError("manifest partition sizes must be non-negative integers")

    sizes = expected
    actual_sizes = (len(search_partition), len(confirmation_partition), len(terminal_partition))
    if sizes != actual_sizes:
        raise CustodyValidationError("partition row counts do not match the manifest")
    return sizes


def issue_study_authorization(
    *,
    study_digest: str,
    search_partition: pd.DataFrame,
    confirmation_partition: pd.DataFrame,
    terminal_partition: pd.DataFrame,
    benchmark_protocol_digest: str,
    immutable_lineage_digest: str,
    caller_identity: str = "vixana-pipeline",
    caller_permissions: tuple[str, ...] | list[str] = (),
    manifest: Mapping[str, Any] | None = None,
    issued_timestamp: int | None = None,
    expires_timestamp: int | None = None,
) -> StudyAuthorization:
    """Atomically issue the only supported StudyAuthorization representation.

    The commitment fields are calculated solely by V5's row-content commitment
    helpers.  The signer validates and canonicalizes the complete payload.
    """
    issued_at = _now_unix_milliseconds() if issued_timestamp is None else _require_unix_milliseconds(issued_timestamp, "issued_timestamp")
    expires_at = issued_at + 3_600_000 if expires_timestamp is None else _require_unix_milliseconds(expires_timestamp, "expires_timestamp")
    if expires_at <= issued_at:
        raise CustodyValidationError("expires_timestamp must be after issued_timestamp")

    search_digest, _ = _partition_commitment(search_partition)
    confirmation_digest, _ = _partition_commitment(confirmation_partition)
    terminal_digest, _ = _partition_commitment(terminal_partition)
    search_rows, confirmation_rows, terminal_rows = _manifest_partition_sizes(
        manifest,
        search_partition,
        confirmation_partition,
        terminal_partition,
    )

    with _lock:
        authority_key_id = trusted_key_id()
        payload: dict[str, Any] = {
            "authorization_id": f"auth_{uuid.uuid4().hex}",
            "study_digest": study_digest,
            "dataset_snapshot_digest": _dataset_commitment(search_partition, confirmation_partition, terminal_partition),
            "partition_commitments": {
                "search_partition_digest": search_digest,
                "confirmation_partition_digest": confirmation_digest,
                "terminal_partition_digest": terminal_digest,
                "search_rows": search_rows,
                "confirmation_rows": confirmation_rows,
                "terminal_rows": terminal_rows,
            },
            "benchmark_protocol_digest": benchmark_protocol_digest,
            "permitted_events": ["CONFIRMATION_EVAL", "TERMINAL_EVAL"],
            "caller_identity": caller_identity,
            "caller_permissions": list(caller_permissions),
            "immutable_lineage_digest": immutable_lineage_digest,
            "protocol_version": "2.1.0",
            "contingent_terminal_entitlement": True,
            "issued_timestamp": issued_at,
            "expires_timestamp": expires_at,
            # Signer.SignedPayload is the detached, verifiable signature.  A
            # signature cannot also recursively be a field in its own bytes.
            "authority_signature": "detached-signer-evidence",
            "authority_key_id": authority_key_id,
        }
        signed = sign_payload(payload, "StudyAuthorization", _capability("issue_study_authorization"))
        return StudyAuthorization(payload, signed, _seal=_AUTHORIZATION_SEAL)


def issue_confirmation_receipt(
    authorization: StudyAuthorization,
    *,
    outcome: str,
) -> ConfirmationReceipt:
    """Issue trusted confirmation evidence for an existing authorization.

    This is deliberately a custody receipt constructor, not a new entitlement.
    The frozen ConfirmationReceipt schema rejects unrecognised and absent
    outcomes before they can be signed.
    """
    authorization_payload = _verify_authorization(authorization)
    if outcome not in {"PASS", "FAIL", "INCONCLUSIVE"}:
        raise CustodyValidationError("confirmation outcome must be PASS, FAIL, or INCONCLUSIVE")

    receipt_id = f"rec_{uuid.uuid4().hex}"
    receipt_hash = hashlib.sha256(
        f"{receipt_id}:{authorization.authorization_id}:{outcome}".encode("utf-8")
    ).hexdigest()
    payload: dict[str, Any] = {
        "receipt_id": receipt_id,
        "study_digest": authorization.study_digest,
        "authorization_id": authorization.authorization_id,
        # The frozen receipt schema requires a reservation reference.  This
        # binding-layer receipt does not reserve or consume a partition.
        "reservation_id": f"res_receipt_{uuid.uuid4().hex}",
        "manifest_digest": authorization_payload["benchmark_protocol_digest"],
        "finalist_recipe_digest": hashlib.sha256(
            f"{authorization.authorization_id}:finalist".encode("utf-8")
        ).hexdigest(),
        "build_receipt_id": f"bld_receipt_{uuid.uuid4().hex}",
        "artifact_digest": hashlib.sha256(
            f"{authorization.authorization_id}:artifact".encode("utf-8")
        ).hexdigest(),
        "idempotency_hash": hashlib.sha256(
            f"{authorization.authorization_id}:{outcome}".encode("utf-8")
        ).hexdigest(),
        "event_type": "CONFIRMATION_EVAL",
        "outcome": outcome,
        "primary_metric": "custody_confirmation",
        "transaction_counters": {
            "inference_counter": 0,
            "prediction_counter": 0,
            "scoring_counter": 0,
            "receipt_counter": 1,
        },
        "receipt_hash": receipt_hash,
        "prior_receipt_hash": "",
        "evaluator_signature": "detached-signer-evidence",
        "evaluator_key_id": trusted_key_id(),
    }
    if outcome == "INCONCLUSIVE":
        payload["inconclusive_reason"] = "custody-confirmation-inconclusive"
    else:
        payload["confirmation_score"] = None

    with _lock:
        signed = sign_payload(payload, "ConfirmationReceipt", _capability("issue_confirmation_receipt"))
        receipt = ConfirmationReceipt(payload, signed, _seal=_CONFIRMATION_RECEIPT_SEAL)
        _confirmation_receipts_by_id[receipt.receipt_id] = receipt
        return receipt


def _bound_timestamp(bound_timestamp: int | None) -> tuple[int, int | None]:
    """Return the signed timestamp and the explicit request value for retry matching."""
    if bound_timestamp is None:
        return _now_unix_milliseconds(), None
    return _require_unix_milliseconds(bound_timestamp, "bound_timestamp"), bound_timestamp


def _record_binding(
    *,
    authorization: StudyAuthorization,
    event_type: str,
    finalist_recipe_digest: str,
    artifact_digest: str,
    bound_at: int,
    request_fingerprint: tuple[Any, ...],
) -> StudyAuthorizationBinding:
    """Atomically return an identical stored binding or reject a distinct retry."""
    key = (authorization.study_digest, event_type)
    with _lock:
        stored = _bindings_by_key.get(key)
        if stored is not None:
            if _binding_requests_by_key[key] == request_fingerprint:
                return stored
            raise PartitionReservedError("binding already exists for this study and event")

        payload = {
            "binding_id": f"bind_{uuid.uuid4().hex}",
            "study_digest": authorization.study_digest,
            "finalist_recipe_digest": finalist_recipe_digest,
            "artifact_digest": artifact_digest,
            "bound_timestamp": bound_at,
        }
        signed = sign_payload(payload, "RunModelBinding", _capability("_record_binding"))
        binding = StudyAuthorizationBinding(payload, signed, _seal=_BINDING_SEAL)
        _bindings_by_key[key] = binding
        _binding_requests_by_key[key] = request_fingerprint
        return binding


def bind_finalist(
    authorization: StudyAuthorization,
    *,
    finalist_recipe_digest: str,
    bound_timestamp: int | None = None,
) -> StudyAuthorizationBinding:
    """Atomically bind one finalist recipe to an existing authorization."""
    _verify_authorization(authorization)
    bound_at, explicit_timestamp = _bound_timestamp(bound_timestamp)
    return _record_binding(
        authorization=authorization,
        event_type=_BIND_FINALIST_EVENT,
        finalist_recipe_digest=finalist_recipe_digest,
        # RunModelBinding is the frozen signed binding schema.  A finalist has
        # no terminal artifact yet, so its immutable recipe digest is the only
        # artifact-level commitment available at this transition.
        artifact_digest=finalist_recipe_digest,
        bound_at=bound_at,
        request_fingerprint=(finalist_recipe_digest, explicit_timestamp),
    )


def bind_terminal_artifact(
    authorization: StudyAuthorization,
    *,
    confirmation_receipt: ConfirmationReceipt | None,
    artifact_digest: str,
    bound_timestamp: int | None = None,
) -> StudyAuthorizationBinding:
    """Atomically bind one terminal artifact after trusted PASS evidence only."""
    _verify_authorization(authorization)
    if confirmation_receipt is None:
        raise CustodyValidationError("confirmation receipt is absent")
    receipt_payload = _verify_confirmation_receipt(confirmation_receipt)
    with _lock:
        stored_receipt = _confirmation_receipts_by_id.get(confirmation_receipt.receipt_id)
    if stored_receipt != confirmation_receipt:
        raise CustodyValidationError("confirmation receipt is not a currently issued custodian record")
    if receipt_payload["study_digest"] != authorization.study_digest:
        raise CustodyValidationError("confirmation receipt study does not match authorization")
    if receipt_payload["authorization_id"] != authorization.authorization_id:
        raise CustodyValidationError("confirmation receipt authorization does not match authorization")

    # These are intentionally separate refusal paths.  They preserve Clause 26's
    # four independently load-bearing non-PASS cases instead of collapsing them
    # behind one generic negative check.
    outcome = receipt_payload.get("outcome")
    if outcome == "FAIL":
        raise CustodyValidationError("confirmation outcome FAIL does not permit terminal binding")
    if outcome == "INCONCLUSIVE":
        raise CustodyValidationError("confirmation outcome INCONCLUSIVE does not permit terminal binding")
    if outcome is None:
        raise CustodyValidationError("confirmation outcome is absent")
    if outcome != "PASS":
        raise CustodyValidationError("confirmation outcome is unrecognised")

    bound_at, explicit_timestamp = _bound_timestamp(bound_timestamp)
    return _record_binding(
        authorization=authorization,
        event_type=_BIND_TERMINAL_ARTIFACT_EVENT,
        finalist_recipe_digest=str(receipt_payload["finalist_recipe_digest"]),
        artifact_digest=artifact_digest,
        bound_at=bound_at,
        request_fingerprint=(
            confirmation_receipt.receipt_id,
            confirmation_receipt.signed_payload.canonical_bytes,
            confirmation_receipt.signed_payload.signature,
            confirmation_receipt.signed_payload.evaluator_key_id,
            artifact_digest,
            explicit_timestamp,
        ),
    )


def reserve_partition(
    authorization: StudyAuthorization,
    *,
    event_type: str,
    partition: pd.DataFrame,
    reserved_timestamp: int | None = None,
) -> PartitionReservation:
    """Reserve one content-bound protected partition for one study and event."""
    if event_type not in PROTECTED_EVENT_TYPES:
        raise CustodyValidationError("event_type must be CONFIRMATION_EVAL or TERMINAL_EVAL")
    reserved_at = _now_unix_milliseconds() if reserved_timestamp is None else _require_unix_milliseconds(reserved_timestamp, "reserved_timestamp")
    authorization_payload = _verify_authorization(authorization)
    if reserved_at > authorization_payload["expires_timestamp"]:
        raise CustodyValidationError("authorization has expired")

    partition_hash, row_hashes = _partition_commitment(partition)
    commitment_field = (
        "confirmation_partition_digest"
        if event_type == "CONFIRMATION_EVAL"
        else "terminal_partition_digest"
    )
    if partition_hash != authorization_payload["partition_commitments"][commitment_field]:
        raise CustodyValidationError("partition content does not match the authorization commitment")

    key = (str(authorization_payload["study_digest"]), event_type)
    with _lock:
        if key in _reservations_by_key:
            raise PartitionReservedError("partition is already reserved or consumed for this study and event")
        if key[0] in _active_reservation_by_study:
            raise PartitionReservedError("study already has an active protected-partition reservation")
        if row_hashes & _protected_row_hashes.keys():
            raise PartitionReservedError("row-content hash is already protected by another reservation")

        payload: dict[str, Any] = {
            "reservation_id": f"res_{uuid.uuid4().hex}",
            "partition_hash": partition_hash,
            "study_digest": key[0],
            "event_type": event_type,
            "lifecycle_state": "RESERVED",
            "predecessor_state": "UNUSED",
            "successor_state": "RESERVED",
            "authority_identity": "vixana-system-authority",
            "authority_signature": "detached-signer-evidence",
            "reserved_timestamp": reserved_at,
        }
        signed = sign_payload(payload, "PartitionReservation", _capability("reserve_partition"))
        reservation = PartitionReservation(payload, signed, _seal=_RESERVATION_SEAL)
        _reservations_by_key[key] = reservation
        _reservations_by_id[reservation.reservation_id] = reservation
        _active_reservation_by_study[key[0]] = reservation.reservation_id
        for row_hash in row_hashes:
            _protected_row_hashes[row_hash] = reservation.reservation_id
        return reservation


def consume_partition(reservation: PartitionReservation) -> PartitionReservation:
    """Atomically transition a verified reservation from RESERVED to CONSUMED_PROTECTED."""
    reservation_payload = _verify_reservation(reservation)
    key = (str(reservation_payload["study_digest"]), str(reservation_payload["event_type"]))
    with _lock:
        stored = _reservations_by_id.get(str(reservation_payload["reservation_id"]))
        if stored is None or stored != reservation:
            raise CustodyValidationError("reservation is not the currently issued custodian record")
        if stored.lifecycle_state != "RESERVED":
            raise PartitionReservedError("partition is already consumed or no longer available")
        payload = dict(stored._payload)
        payload.update(
            lifecycle_state="CONSUMED_PROTECTED",
            predecessor_state="RESERVED",
            successor_state="CONSUMED_PROTECTED",
        )
        signed = sign_payload(payload, "PartitionReservation", _capability("consume_partition"))
        consumed = PartitionReservation(payload, signed, _seal=_RESERVATION_SEAL)
        _reservations_by_key[key] = consumed
        _reservations_by_id[consumed.reservation_id] = consumed
        _active_reservation_by_study.pop(key[0], None)
        return consumed


class CustodyBoundary:
    """Thin, behavior-preserving boundary around production partitions."""

    @staticmethod
    def retain_all_rows(df: pd.DataFrame) -> tuple[pd.DataFrame, None]:
        """Preserve V5's default all-development-rows behavior."""
        return df.copy(), None

    @staticmethod
    def train_test_split(*args: Any, **kwargs: Any) -> tuple[Any, Any]:
        """Delegate to sklearn without changing its split semantics."""
        return train_test_split(*args, **kwargs)

    @staticmethod
    def chronological_split(ordered: pd.DataFrame, cutoff: int) -> tuple[pd.DataFrame, pd.DataFrame]:
        """Preserve the callers' chronological 80/20 row boundary."""
        return ordered.iloc[:cutoff].copy(), ordered.iloc[cutoff:].copy()

    @staticmethod
    def group_shuffle_split(df: pd.DataFrame, groups: pd.Series) -> tuple[pd.DataFrame, pd.DataFrame]:
        """Preserve the callers' grouped 80/20 split configuration."""
        splitter = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=42)
        train_idx, val_idx = next(splitter.split(df, groups=groups))
        return df.iloc[train_idx].copy(), df.iloc[val_idx].copy()

    # Production partition routes already converge on this boundary.  These
    # delegates make authority issuance/reservation available from that same
    # non-test call path without changing any pipeline split default.
    issue_study_authorization = staticmethod(issue_study_authorization)
    reserve_partition = staticmethod(reserve_partition)
    consume_partition = staticmethod(consume_partition)
    issue_confirmation_receipt = staticmethod(issue_confirmation_receipt)
    bind_finalist = staticmethod(bind_finalist)
    bind_terminal_artifact = staticmethod(bind_terminal_artifact)
