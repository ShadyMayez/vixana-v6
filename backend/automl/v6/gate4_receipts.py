"""Append-only digest-chained receipts for Gate 4 authority transitions."""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from .canonical import canonical_digest, to_primitive
from .manifest import write_json_exclusive


GATE4_RECEIPT_SCHEMA_VERSION = "vixana.v6.gate4-receipt/1.0"


class Gate4ReceiptKind(str, Enum):
    ATTEMPT = "ATTEMPT"
    PROPOSAL = "PROPOSAL"
    ADMISSION = "ADMISSION"
    COMPILED_ARTIFACT = "COMPILED_ARTIFACT"
    EXECUTION = "EXECUTION"
    EVALUATION = "EVALUATION"
    BEAM_TRANSITION = "BEAM_TRANSITION"
    AGENT_COMPLETION = "AGENT_COMPLETION"


@dataclass(frozen=True, slots=True)
class Gate4Receipt:
    run_id: str
    sequence: int
    kind: Gate4ReceiptKind
    payload_digest: str
    bindings: tuple[tuple[str, str], ...]
    previous_receipt_digest: str | None
    authorization_decision_id: str
    schema_version: str = GATE4_RECEIPT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.run_id.startswith("run_v6_") or self.sequence < 0:
            raise ValueError("Gate 4 receipt requires valid run and sequence")
        if len(self.payload_digest) != 64:
            raise ValueError("Gate 4 receipt payload must use a SHA-256 identity")
        names = [name for name, _value in self.bindings]
        if len(names) != len(set(names)) or any(
            not name.strip() or not value.strip() for name, value in self.bindings
        ):
            raise ValueError("Gate 4 receipt bindings must be named and unique")
        if self.previous_receipt_digest is not None and len(self.previous_receipt_digest) != 64:
            raise ValueError("Gate 4 receipt chain identity is malformed")
        if not self.authorization_decision_id.startswith("decision_"):
            raise ValueError("Gate 4 receipts require an authorization decision")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def to_dict(self) -> dict[str, Any]:
        payload = to_primitive(self)
        payload["receipt_digest"] = self.digest
        return payload

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "Gate4Receipt":
        receipt = cls(
            run_id=str(value["run_id"]),
            sequence=int(value["sequence"]),
            kind=Gate4ReceiptKind(str(value["kind"])),
            payload_digest=str(value["payload_digest"]),
            bindings=tuple(
                (str(name), str(binding)) for name, binding in value.get("bindings", ())
            ),
            previous_receipt_digest=(
                str(value["previous_receipt_digest"])
                if value.get("previous_receipt_digest") is not None
                else None
            ),
            authorization_decision_id=str(value["authorization_decision_id"]),
            schema_version=str(
                value.get("schema_version", GATE4_RECEIPT_SCHEMA_VERSION)
            ),
        )
        if value.get("receipt_digest") != receipt.digest:
            raise ValueError("Gate 4 receipt digest does not match its content")
        return receipt


class Gate4ReceiptStore:
    def __init__(
        self,
        run_directory: Path,
        *,
        run_id: str,
        authorization_decision_id: str,
    ) -> None:
        self._directory = run_directory / "agent_receipts"
        self._run_id = run_id
        self._authorization_decision_id = authorization_decision_id
        self._receipts: list[Gate4Receipt] = []

    @property
    def receipts(self) -> tuple[Gate4Receipt, ...]:
        return tuple(self._receipts)

    @property
    def digest(self) -> str:
        return canonical_digest({"receipts": self.receipts})

    def append(
        self,
        kind: Gate4ReceiptKind,
        *,
        payload: object,
        bindings: tuple[tuple[str, str], ...] = (),
    ) -> Gate4Receipt:
        sequence = len(self._receipts)
        receipt = Gate4Receipt(
            run_id=self._run_id,
            sequence=sequence,
            kind=kind,
            payload_digest=canonical_digest(payload),
            bindings=bindings,
            previous_receipt_digest=(
                self._receipts[-1].digest if self._receipts else None
            ),
            authorization_decision_id=self._authorization_decision_id,
        )
        path = self._directory / f"{sequence:04d}_{kind.value.lower()}.json"
        write_json_exclusive(path, receipt.to_dict())
        self._receipts.append(receipt)
        return receipt

    @classmethod
    def load(
        cls,
        run_directory: Path,
        *,
        run_id: str,
        authorization_decision_id: str,
    ) -> "Gate4ReceiptStore":
        store = cls(
            run_directory,
            run_id=run_id,
            authorization_decision_id=authorization_decision_id,
        )
        directory = run_directory / "agent_receipts"
        if not directory.exists():
            return store
        previous: str | None = None
        for sequence, path in enumerate(sorted(directory.glob("*.json"))):
            receipt = Gate4Receipt.from_dict(
                json.loads(path.read_text(encoding="utf-8"))
            )
            if receipt.run_id != run_id or receipt.sequence != sequence:
                raise ValueError("Gate 4 receipt run or sequence mismatch")
            expected_stem = f"{sequence:04d}_{receipt.kind.value.lower()}"
            if path.stem != expected_stem:
                raise ValueError("Gate 4 receipt filename does not match content")
            if receipt.previous_receipt_digest != previous:
                raise ValueError("Gate 4 receipt chain is broken")
            if receipt.authorization_decision_id != authorization_decision_id:
                raise ValueError("Gate 4 receipt uses another authorization decision")
            store._receipts.append(receipt)
            previous = receipt.digest
        return store
