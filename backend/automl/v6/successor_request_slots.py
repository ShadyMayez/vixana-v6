"""Exact prospective Arm3 model-request and physical-send coordinates."""

from __future__ import annotations

from typing import Any, Iterable

from .canonical import canonical_digest


SLOT_SCHEMA = "vixana.v6.successor-model-request-slot/1.0"


def _slot(spec_digest: str, experiment_id: str, task_id: int, kind: str, ordinal: int) -> dict[str, Any]:
    coordinates = {
        "schema_version": SLOT_SCHEMA,
        "experiment_specification_digest": spec_digest,
        "experiment_id": experiment_id,
        "task_id": task_id,
        "arm": "ARM3",
        "kind": kind,
        "ordinal": ordinal,
    }
    return {**coordinates, "slot_id": canonical_digest(coordinates)}


def build_request_slots(
    spec_digest: str, experiment_id: str, roster_tasks: Iterable[int],
    admissible_tasks: Iterable[int], max_ordinal: int = 6,
) -> dict[str, list[dict[str, Any]]]:
    roster = tuple(roster_tasks)
    admissible = set(admissible_tasks)
    if len(spec_digest) != 64 or not experiment_id or max_ordinal != 6:
        raise ValueError("frozen request-slot domain required")
    if len(roster) != len(set(roster)) or not admissible.issubset(roster):
        raise ValueError("admissible tasks must be an exact roster subset")
    result: dict[str, list[dict[str, Any]]] = {"logical": [], "physical": [], "repair": []}
    for task_id in roster:
        if task_id not in admissible:
            continue
        for ordinal in range(1, max_ordinal + 1):
            result["logical"].append(_slot(spec_digest, experiment_id, task_id, "LOGICAL_REQUEST", ordinal))
            result["physical"].append(_slot(spec_digest, experiment_id, task_id, "PHYSICAL_SEND", ordinal))
    return result


def validate_request_slots(
    candidate: object, spec_digest: str, experiment_id: str,
    roster_tasks: Iterable[int], admissible_tasks: Iterable[int], max_ordinal: int = 6,
) -> None:
    expected = build_request_slots(spec_digest, experiment_id, roster_tasks, admissible_tasks, max_ordinal)
    if candidate != expected:
        raise ValueError("exact prospective request/send slot membership mismatch")


class RequestSlotAuthority:
    """In-memory gate; durable consumption is owned by the model-send ledger."""

    def __init__(self, slots: dict[str, list[dict[str, Any]]]) -> None:
        if set(slots) != {"logical", "physical", "repair"}:
            raise ValueError("exact request/send slot sections required")
        for kind, section in (("LOGICAL_REQUEST", "logical"), ("PHYSICAL_SEND", "physical")):
            for row in slots[section]:
                coordinates = {key: value for key, value in row.items() if key != "slot_id"}
                if (set(row) != {
                        "schema_version", "experiment_specification_digest", "experiment_id",
                        "task_id", "arm", "kind", "ordinal", "slot_id",
                    } or row["schema_version"] != SLOT_SCHEMA or row["arm"] != "ARM3"
                        or row["kind"] != kind or row["slot_id"] != canonical_digest(coordinates)):
                    raise ValueError("forged request/send slot")
        self._logical = {row["slot_id"]: row for row in slots["logical"]}
        self._physical = {row["slot_id"]: row for row in slots["physical"]}
        if (len(self._logical) != len(slots["logical"])
                or len(self._physical) != len(slots["physical"])
                or slots["repair"]):
            raise ValueError("duplicate slot or unauthorized repair slot")
        self._logical_used: set[str] = set()
        self._physical_used: set[str] = set()

    def require_logical(self, slot_id: str, *, task_id: int, ordinal: int) -> None:
        row = self._logical.get(slot_id)
        if row is None:
            raise ValueError("unregistered logical request slot")
        if row["task_id"] != task_id:
            raise ValueError("logical request slot task mismatch")
        if row["ordinal"] != ordinal:
            raise ValueError("logical request ordinal mismatch")
        if slot_id in self._logical_used:
            raise ValueError("logical request slot consumed")
        self._logical_used.add(slot_id)

    def require_physical(
        self, slot_id: str, *, task_id: int, ordinal: int, logical_slot_id: str,
    ) -> None:
        row = self._physical.get(slot_id)
        if row is None:
            raise ValueError("unregistered physical send slot")
        if row["task_id"] != task_id:
            raise ValueError("physical send slot task mismatch")
        if row["ordinal"] != ordinal:
            raise ValueError("physical send ordinal mismatch")
        logical = self._logical.get(logical_slot_id)
        if logical is None or logical["task_id"] != task_id or logical_slot_id not in self._logical_used:
            raise ValueError("physical send lacks authorized logical request")
        if slot_id in self._physical_used:
            raise ValueError("physical send slot consumed")
        self._physical_used.add(slot_id)
