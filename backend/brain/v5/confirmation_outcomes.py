"""Typed, signed terminal outcomes for failed confirmation evaluation."""

from __future__ import annotations

import copy
import uuid
from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType
from typing import Any, Mapping

from backend.governance.custody import ConfirmationReceipt
from backend.governance.signer import (
    SignedPayload,
    issue_signing_capability,
    sign_payload,
    verify_payload,
)


class ConfirmationFailureOutcome(str, Enum):
    """The only confirmation outcomes that terminate a study."""

    FAIL = "FAIL"
    INCONCLUSIVE = "INCONCLUSIVE"


def _failure_outcome(value: ConfirmationFailureOutcome | str | Enum) -> ConfirmationFailureOutcome:
    """Normalize compatible typed outcomes while rejecting non-failure values."""
    raw_value = value.value if isinstance(value, Enum) else value
    try:
        return ConfirmationFailureOutcome(raw_value)
    except ValueError as exc:
        raise ValueError("confirmation failure outcome must be FAIL or INCONCLUSIVE") from exc


def _reason_code(value: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError("confirmation failure reason_code must be a non-empty string")
    if value in {outcome.value for outcome in ConfirmationFailureOutcome}:
        raise ValueError("confirmation failure reason_code must be distinct from the outcome")
    return value


class ConfirmationFailedError(RuntimeError):
    """Terminal signal emitted when confirmation does not pass."""

    def __init__(
        self,
        outcome: ConfirmationFailureOutcome | str | Enum,
        reason_code: str,
    ) -> None:
        self.outcome = _failure_outcome(outcome)
        self.reason_code = _reason_code(reason_code)
        super().__init__(f"confirmation {self.outcome.value}: {self.reason_code}")


class ResumeUnsupportedUnderConfirmationError(RuntimeError):
    """A resumed run has no trustworthy confirmation partition to evaluate."""

    reason_code = "RESUME_UNSUPPORTED_UNDER_CONFIRMATION"

    def __init__(self) -> None:
        super().__init__(
            "resume is unsupported because no governed confirmation partition is available"
        )


@dataclass(frozen=True, slots=True, init=False)
class ConfirmationFailureReceipt:
    """Signed termination evidence bound to a verified custody confirmation receipt."""

    _payload: Mapping[str, Any]
    _signed_payload: SignedPayload

    def __init__(
        self,
        confirmation_receipt: ConfirmationReceipt,
        *,
        outcome: ConfirmationFailureOutcome | str | Enum,
        reason_code: str,
    ) -> None:
        failure_outcome = _failure_outcome(outcome)
        normalized_reason_code = _reason_code(reason_code)
        if not isinstance(confirmation_receipt, ConfirmationReceipt):
            raise TypeError("confirmation_receipt must be a custodian-issued ConfirmationReceipt")

        confirmation_payload = dict(confirmation_receipt.payload)
        verification = verify_payload(confirmation_payload, confirmation_receipt.signed_payload)
        if not verification:
            raise ValueError(
                f"confirmation_receipt signature verification failed: {verification.reason_code}"
            )
        if confirmation_payload["outcome"] != failure_outcome.value:
            raise ValueError("failure outcome must match the ledger-bound confirmation receipt")

        payload: dict[str, Any] = {
            "receipt_id": f"term_rec_{uuid.uuid4().hex}",
            "study_digest": confirmation_payload["study_digest"],
            "authorization_id": confirmation_payload["authorization_id"],
            "reservation_id": confirmation_payload["reservation_id"],
            "confirmation_receipt_id": confirmation_payload["receipt_id"],
            "confirmation_receipt_hash": confirmation_payload["receipt_hash"],
            "outcome": failure_outcome.value,
            "reason_code": normalized_reason_code,
        }
        # Registration ensures this receipt verifies only through the trusted
        # public-key registry, using the same Ed25519 signer as custody.
        signed = sign_payload(
            payload,
            "ConfirmationFailureReceipt",
            issue_signing_capability(
                principal="confirmation_failure_receipt",
                issuer="backend.brain.v5.confirmation_outcomes"),
        )
        object.__setattr__(self, "_payload", MappingProxyType(copy.deepcopy(payload)))
        object.__setattr__(self, "_signed_payload", signed)

    @classmethod
    def issue(
        cls,
        confirmation_receipt: ConfirmationReceipt,
        *,
        outcome: ConfirmationFailureOutcome | str | Enum,
        reason_code: str,
    ) -> "ConfirmationFailureReceipt":
        """Issue signed terminal evidence from the consumed confirmation receipt."""
        return cls(
            confirmation_receipt,
            outcome=outcome,
            reason_code=reason_code,
        )

    @property
    def payload(self) -> Mapping[str, Any]:
        """Return an immutable copy of the signed schema-shaped payload."""
        return MappingProxyType(copy.deepcopy(dict(self._payload)))

    @property
    def signed_payload(self) -> SignedPayload:
        return self._signed_payload

    @property
    def outcome(self) -> ConfirmationFailureOutcome:
        return ConfirmationFailureOutcome(self._payload["outcome"])

    @property
    def reason_code(self) -> str:
        return str(self._payload["reason_code"])
