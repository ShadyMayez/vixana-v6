"""Append-only Gate 5 migration events and rollout-policy activation."""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .canonical import canonical_digest, to_primitive
from .gate5_types import (
    ArchitectureDispatchPlan,
    InFlightRule,
    MigrationEventType,
    MigrationPolicy,
    MigrationReceipt,
    RolloutState,
)
from .manifest import write_json_exclusive


MIGRATION_EVENT_SCHEMA_VERSION = "vixana.v6.migration-event/1.0"


@dataclass(frozen=True, slots=True)
class MigrationEvent:
    event_id: str
    sequence: int
    timestamp: str
    event_type: MigrationEventType
    request_id: str | None
    run_id: str | None
    migration_policy_identity: str
    previous_event_digest: str | None
    evidence_refs: tuple[str, ...]
    payload: dict[str, Any]
    schema_version: str = MIGRATION_EVENT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != MIGRATION_EVENT_SCHEMA_VERSION:
            raise ValueError("unsupported migration event schema")
        if not self.event_id.startswith("migration_event_"):
            raise ValueError("migration event identity is malformed")
        if self.sequence <= 0 or not self.timestamp.strip():
            raise ValueError("migration events require ordered time evidence")
        if not self.migration_policy_identity.startswith("migration:"):
            raise ValueError("migration event requires a policy identity")
        if len(set(self.evidence_refs)) != len(self.evidence_refs):
            raise ValueError("migration evidence references must be unique")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def to_dict(self) -> dict[str, Any]:
        payload = to_primitive(self)
        payload["event_digest"] = self.digest
        return payload


class MigrationEventLedger:
    """A deterministic hash chain; it never stores dataset or model payloads."""

    def __init__(
        self,
        root: Path | None = None,
        *,
        clock: Callable[[], str] | None = None,
    ) -> None:
        self._root = root
        self._clock = clock or (
            lambda: datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        )
        self._lock = threading.RLock()
        self._events: list[MigrationEvent] = []
        self._event_digests: list[str] = []
        if root is not None and root.exists():
            self._load()

    @property
    def events(self) -> tuple[MigrationEvent, ...]:
        return tuple(self._events)

    @property
    def next_sequence(self) -> int:
        return len(self._events) + 1

    @property
    def previous_digest(self) -> str | None:
        return self._events[-1].digest if self._events else None

    def timestamp(self) -> str:
        """Return one ledger-owned timestamp for a pending receipt/event pair."""

        return self._clock()

    def append_commitment(
        self,
        receipt: MigrationReceipt,
        *,
        plan: ArchitectureDispatchPlan | None,
        request_id: str,
    ) -> MigrationEvent:
        event_type = (
            MigrationEventType.ADMISSION_COMMITTED
            if receipt.run_id is not None
            else MigrationEventType.REQUEST_REFUSED
        )
        if (receipt.run_id is not None) != (plan is not None):
            raise ValueError("admitted commitment must include exactly one dispatch plan")
        return self.append(
            event_type,
            request_id=request_id,
            run_id=receipt.run_id,
            migration_policy_identity=receipt.migration_policy_identity,
            evidence_refs=(
                (receipt.receipt_id, plan.plan_id)
                if plan is not None
                else (receipt.receipt_id,)
            ),
            payload={
                "receipt": to_primitive(receipt),
                "receipt_digest": receipt.digest,
                "dispatch_plan": to_primitive(plan) if plan is not None else None,
                "dispatch_plan_digest": plan.digest if plan is not None else None,
            },
            expected_sequence=receipt.sequence,
            expected_timestamp=receipt.timestamp,
            expected_previous_digest=receipt.previous_event_digest,
            expected_event_id=receipt.commitment_event_id,
        )

    def append(
        self,
        event_type: MigrationEventType,
        *,
        request_id: str | None,
        run_id: str | None,
        migration_policy_identity: str,
        evidence_refs: tuple[str, ...] = (),
        payload: dict[str, Any] | None = None,
        expected_sequence: int | None = None,
        expected_timestamp: str | None = None,
        expected_previous_digest: str | None = None,
        expected_event_id: str | None = None,
    ) -> MigrationEvent:
        with self._lock:
            sequence = self.next_sequence
            previous = self.previous_digest
            if expected_sequence is not None and expected_sequence != sequence:
                raise ValueError("migration event sequence is stale")
            if expected_previous_digest is not None and expected_previous_digest != previous:
                raise ValueError("migration event chain changed before commitment")
            timestamp = expected_timestamp or self._clock()
            body = {
                "sequence": sequence,
                "timestamp": timestamp,
                "event_type": event_type.value,
                "request_id": request_id,
                "run_id": run_id,
                "migration_policy_identity": migration_policy_identity,
                "previous_event_digest": previous,
                "evidence_refs": evidence_refs,
                "payload": payload or {},
            }
            event = MigrationEvent(
                event_id=expected_event_id or f"migration_event_{canonical_digest(body)[:24]}",
                sequence=sequence,
                timestamp=timestamp,
                event_type=event_type,
                request_id=request_id,
                run_id=run_id,
                migration_policy_identity=migration_policy_identity,
                previous_event_digest=previous,
                evidence_refs=evidence_refs,
                payload=payload or {},
            )
            if self._root is not None:
                path = self._root / f"event_{sequence:08d}.json"
                write_json_exclusive(path, event.to_dict())
            self._events.append(event)
            self._event_digests.append(event.digest)
            return event

    def verify_committed_admission(
        self,
        receipt: MigrationReceipt,
        plan: ArchitectureDispatchPlan,
    ) -> MigrationEvent:
        """Prove exact receipt/plan membership in the authoritative hash chain."""

        with self._lock:
            self.verify_integrity()
            index = receipt.sequence - 1
            if index < 0 or index >= len(self._events):
                raise ValueError("admission commitment sequence is absent from the ledger")
            event = self._events[index]
            if event.event_type is not MigrationEventType.ADMISSION_COMMITTED:
                raise ValueError("ledger sequence is not an admission commitment")
            if event.event_id != receipt.commitment_event_id:
                raise ValueError("admission commitment event identity differs")
            if event.sequence != receipt.sequence:
                raise ValueError("admission commitment sequence differs")
            if event.previous_event_digest != receipt.previous_event_digest:
                raise ValueError("admission commitment chain position differs")
            if event.run_id != receipt.run_id or receipt.run_id != plan.run_id:
                raise ValueError("admission commitment run identity differs")
            if event.evidence_refs != (receipt.receipt_id, plan.plan_id):
                raise ValueError("admission commitment evidence identities differ")
            if event.migration_policy_identity != receipt.migration_policy_identity:
                raise ValueError("admission commitment policy identity differs")
            if event.payload.get("receipt_digest") != receipt.digest:
                raise ValueError("receipt is not the ledger-committed artifact")
            if event.payload.get("dispatch_plan_digest") != plan.digest:
                raise ValueError("dispatch plan is not the ledger-committed artifact")
            if event.payload.get("receipt") != to_primitive(receipt):
                raise ValueError("committed receipt payload differs")
            if event.payload.get("dispatch_plan") != to_primitive(plan):
                raise ValueError("committed dispatch-plan payload differs")
            return event

    def verify_integrity(self) -> None:
        previous: str | None = None
        for index, event in enumerate(self._events):
            if event.sequence != index + 1 or event.previous_event_digest != previous:
                raise ValueError("migration ledger hash chain is broken")
            if index >= len(self._event_digests) or event.digest != self._event_digests[index]:
                raise ValueError("migration ledger event changed after commitment")
            previous = event.digest

    def has_consumed_policy_capability(self, capability_digest: str) -> bool:
        return any(
            event.event_type is MigrationEventType.POLICY_ACTIVATED
            and event.payload.get("capability_digest") == capability_digest
            for event in self._events
        )

    def health_view(self) -> dict[str, Any]:
        """Derived observability only; this result has no mutation authority."""

        counts = {
            event_type.value: sum(
                event.event_type is event_type for event in self._events
            )
            for event_type in MigrationEventType
        }
        admitted = counts[MigrationEventType.ADMISSION_COMMITTED.value]
        failed = counts[MigrationEventType.RUN_FAILED.value]
        completed = counts[MigrationEventType.RUN_COMPLETED.value]
        degraded = counts[MigrationEventType.RUN_COMPLETED_DEGRADED.value]
        incomplete = counts[MigrationEventType.RUN_INCOMPLETE_FINALIZATION.value]
        cancelled = counts[MigrationEventType.RUN_CANCELLED.value]
        blocked = counts[MigrationEventType.RUN_BLOCKED.value]
        terminal = completed + degraded + failed + incomplete + cancelled + blocked
        return {
            "schema_version": "vixana.v6.migration-health/1.0",
            "authoritative": False,
            "latest_sequence": len(self._events),
            "latest_event_digest": self.previous_digest,
            "event_counts": counts,
            "admitted_runs": admitted,
            "observed_terminal_runs": terminal,
            "failure_rate": (
                (failed + incomplete + blocked) / terminal if terminal else None
            ),
        }

    def recommend_rollback(
        self,
        *,
        migration_policy_identity: str,
        rule_identity: str,
        evidence_refs: tuple[str, ...],
        reason_code: str,
    ) -> MigrationEvent:
        if not rule_identity.strip() or not reason_code.strip() or not evidence_refs:
            raise ValueError("rollback recommendation requires rule and evidence identities")
        return self.append(
            MigrationEventType.ROLLBACK_RECOMMENDED,
            request_id=None,
            run_id=None,
            migration_policy_identity=migration_policy_identity,
            evidence_refs=evidence_refs,
            payload={
                "rule_identity": rule_identity,
                "reason_code": reason_code,
                "advisory_only": True,
            },
        )

    def replay_policy(self, initial: MigrationPolicy) -> MigrationPolicy:
        policy = initial
        for event in self._events:
            if event.event_type is not MigrationEventType.POLICY_ACTIVATED:
                continue
            raw = event.payload.get("policy")
            if not isinstance(raw, dict):
                raise ValueError("policy activation event lacks reconstructable policy")
            policy = MigrationPolicy(
                rollout_state=RolloutState(raw["rollout_state"]),
                in_flight_rule=InFlightRule(raw["in_flight_rule"]),
                known_architectures=tuple(raw["known_architectures"]),
                policy_version=raw["policy_version"],
            )
            if policy.identity.value != event.migration_policy_identity:
                raise ValueError("replayed migration policy identity differs from event")
        return policy

    def _load(self) -> None:
        assert self._root is not None
        for path in sorted(self._root.glob("event_*.json")):
            raw = json.loads(path.read_text(encoding="utf-8"))
            event = MigrationEvent(
                event_id=raw["event_id"],
                sequence=int(raw["sequence"]),
                timestamp=raw["timestamp"],
                event_type=MigrationEventType(raw["event_type"]),
                request_id=raw.get("request_id"),
                run_id=raw.get("run_id"),
                migration_policy_identity=raw["migration_policy_identity"],
                previous_event_digest=raw.get("previous_event_digest"),
                evidence_refs=tuple(raw.get("evidence_refs", ())),
                payload=dict(raw.get("payload", {})),
                schema_version=raw.get("schema_version", MIGRATION_EVENT_SCHEMA_VERSION),
            )
            if event.sequence != self.next_sequence:
                raise ValueError("migration ledger sequence is not contiguous")
            if event.previous_event_digest != self.previous_digest:
                raise ValueError("migration ledger hash chain is broken")
            if raw.get("event_digest") != event.digest:
                raise ValueError("migration event digest does not match persisted content")
            self._events.append(event)
            self._event_digests.append(event.digest)
