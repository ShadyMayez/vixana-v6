"""Digest-chained, append-only receipts for protected evaluation."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from .canonical import canonical_digest, to_primitive
from .manifest import write_json_exclusive


RECEIPT_SCHEMA_VERSION = "vixana.v6.protected-receipt/1.0"
_SHA256_RE = re.compile(r"^[a-f0-9]{64}$")


class ReceiptKind(str, Enum):
    PREREGISTRATION = "PREREGISTRATION"
    PROMOTION_ACCESS = "PROMOTION_ACCESS"
    PROMOTION_EVIDENCE_REJECTED = "PROMOTION_EVIDENCE_REJECTED"
    PROMOTION_DECISION = "PROMOTION_DECISION"
    REFIT_LOCK = "REFIT_LOCK"
    REFIT_OUTCOME = "REFIT_OUTCOME"
    ARTIFACT_FREEZE = "ARTIFACT_FREEZE"
    TERMINAL_ACCESS = "TERMINAL_ACCESS"
    TERMINAL_EVIDENCE_REJECTED = "TERMINAL_EVIDENCE_REJECTED"
    TERMINAL_REPORT = "TERMINAL_REPORT"
    FINALIZED = "FINALIZED"


@dataclass(frozen=True, slots=True)
class ProtectedReceipt:
    run_id: str
    sequence: int
    kind: ReceiptKind
    payload_digest: str
    bindings: tuple[tuple[str, str], ...]
    previous_receipt_digest: str | None
    authorization_decision_id: str
    schema_version: str = RECEIPT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.run_id.startswith("run_v6_"):
            raise ValueError("protected receipt requires a V6 run identity")
        if self.sequence < 0:
            raise ValueError("receipt sequence must be non-negative")
        if _SHA256_RE.fullmatch(self.payload_digest) is None:
            raise ValueError("receipt payload identity must be a SHA-256 digest")
        binding_names = [name for name, _value in self.bindings]
        if any(not name.strip() or not value.strip() for name, value in self.bindings):
            raise ValueError("receipt custody bindings cannot be blank")
        if len(binding_names) != len(set(binding_names)):
            raise ValueError("receipt custody binding names must be unique")
        if self.previous_receipt_digest is not None:
            if _SHA256_RE.fullmatch(self.previous_receipt_digest) is None:
                raise ValueError("previous receipt identity must be a SHA-256 digest")
        if not self.authorization_decision_id.startswith("decision_"):
            raise ValueError("protected receipts require an authorization decision")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def to_dict(self) -> dict[str, Any]:
        payload = to_primitive(self)
        payload["receipt_digest"] = self.digest
        return payload

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "ProtectedReceipt":
        receipt = cls(
            run_id=str(value["run_id"]),
            sequence=int(value["sequence"]),
            kind=ReceiptKind(str(value["kind"])),
            payload_digest=str(value["payload_digest"]),
            bindings=tuple(
                (str(name), str(binding_value))
                for name, binding_value in value.get("bindings", ())
            ),
            previous_receipt_digest=(
                str(value["previous_receipt_digest"])
                if value.get("previous_receipt_digest") is not None
                else None
            ),
            authorization_decision_id=str(value["authorization_decision_id"]),
            schema_version=str(value.get("schema_version", RECEIPT_SCHEMA_VERSION)),
        )
        if value.get("receipt_digest") != receipt.digest:
            raise ValueError("protected receipt digest does not match its content")
        return receipt


class ProtectedReceiptStore:
    def __init__(self, run_directory: Path, *, run_id: str) -> None:
        self._directory = run_directory / "protected_receipts"
        self._run_id = run_id
        self._receipts: list[ProtectedReceipt] = []

    @property
    def receipts(self) -> tuple[ProtectedReceipt, ...]:
        return tuple(self._receipts)

    @property
    def digest(self) -> str:
        return canonical_digest({"receipts": self.receipts})

    def append(
        self,
        kind: ReceiptKind,
        *,
        payload: object,
        bindings: tuple[tuple[str, str], ...] = (),
        authorization_decision_id: str,
    ) -> ProtectedReceipt:
        sequence = len(self._receipts)
        previous = self._receipts[-1].digest if self._receipts else None
        receipt = ProtectedReceipt(
            run_id=self._run_id,
            sequence=sequence,
            kind=kind,
            payload_digest=canonical_digest(payload),
            bindings=bindings,
            previous_receipt_digest=previous,
            authorization_decision_id=authorization_decision_id,
        )
        path = self._directory / f"{sequence:04d}_{kind.value.lower()}.json"
        write_json_exclusive(path, receipt.to_dict())
        self._receipts.append(receipt)
        return receipt

    @classmethod
    def load(cls, run_directory: Path, *, run_id: str) -> "ProtectedReceiptStore":
        store = cls(run_directory, run_id=run_id)
        directory = run_directory / "protected_receipts"
        if not directory.exists():
            return store
        paths = sorted(directory.glob("*.json"))
        previous: str | None = None
        for expected_sequence, path in enumerate(paths):
            raw = json.loads(path.read_text(encoding="utf-8"))
            receipt = ProtectedReceipt.from_dict(raw)
            if receipt.run_id != run_id:
                raise ValueError("receipt belongs to another run")
            if receipt.sequence != expected_sequence:
                raise ValueError("protected receipt sequence is not contiguous")
            expected_prefix = f"{expected_sequence:04d}_{receipt.kind.value.lower()}"
            if path.stem != expected_prefix:
                raise ValueError("protected receipt filename does not match its content")
            if receipt.previous_receipt_digest != previous:
                raise ValueError("protected receipt chain is broken")
            store._receipts.append(receipt)
            previous = receipt.digest
        return store
