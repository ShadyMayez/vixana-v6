"""Schema and identifier validation at the runtime signing boundary."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterator

import jsonschema
from referencing import Registry, Resource


class SchemaValidationError(ValueError):
    """Payload failed the governing schema before canonicalization or signing."""

    reason_code = "SCHEMA_VALIDATION_FAILED"


# The values mirror the normative schema registry.  Prefixes distinguish ID
# namespaces while the suffix permits stable, URL-safe implementation IDs.
ID_PATTERNS: dict[str, str] = {
    "authorization_id": r"^auth_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$",
    "authority_key_id": r"^key_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$",
    "snapshot_id": r"^(?:ds|bs)_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$",
    "manifest_id": r"^man_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$",
    "reservation_id": r"^res_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$",
    "transition_id": r"^tr_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$",
    "candidate_id": r"^cand_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$",
    "recipe_id": r"^rec_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$",
    "build_receipt_id": r"^bld_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$",
    "request_id": r"^req_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$",
    "finalist_recipe_id": r"^rec_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$",
    "receipt_id": r"^(?:rec|term_rec)_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$",
    "confirmation_receipt_id": r"^rec_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$",
    "evaluator_key_id": r"^key_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$",
    "binding_id": r"^bind_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$",
    "observation_id": r"^obs_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$",
    "audit_id": r"^aud_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$",
    "bundle_id": r"^bndl_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$",
    "catalog_id": r"^cat_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$",
}


# This runtime schema is deliberately kept beside the validation boundary.
# The frozen registry cannot be edited by implementation work packages, while
# the failure receipt still needs to be canonicalized and signed as a complete
# governance payload.  Its source ConfirmationReceipt remains the custody
# ledger record that proves the protected confirmation event was consumed.
_CONFIRMATION_FAILURE_RECEIPT_SCHEMA: dict[str, Any] = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "$id": "https://vixana.org/schemas/v2.1/ConfirmationFailureReceipt.json",
    "title": "ConfirmationFailureReceipt",
    "version": "2.1.0",
    "type": "object",
    "additionalProperties": False,
    "required": [
        "receipt_id",
        "study_digest",
        "authorization_id",
        "reservation_id",
        "confirmation_receipt_id",
        "confirmation_receipt_hash",
        "outcome",
        "reason_code",
    ],
    "properties": {
        "receipt_id": {"type": "string", "pattern": "^term_rec_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$"},
        "study_digest": {"type": "string", "pattern": "^[a-f0-9]{64}$"},
        "authorization_id": {"type": "string", "pattern": "^auth_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$"},
        "reservation_id": {"type": "string", "pattern": "^res_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$"},
        "confirmation_receipt_id": {"type": "string", "pattern": "^rec_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$"},
        "confirmation_receipt_hash": {"type": "string", "pattern": "^[a-f0-9]{64}$"},
        "outcome": {"type": "string", "enum": ["FAIL", "INCONCLUSIVE"]},
        "reason_code": {"type": "string", "pattern": "^[A-Z][A-Z0-9_]{2,127}$"},
    },
}


def validate_identifier(field_name: str, value: Any) -> None:
    """Validate one typed identifier when its field belongs to a known namespace."""
    pattern = ID_PATTERNS.get(field_name)
    if pattern is None:
        return
    if not isinstance(value, str) or re.fullmatch(pattern, value) is None:
        raise SchemaValidationError(f"{field_name} does not match its typed ID format")


def _registry_path() -> Path:
    return Path(__file__).resolve().parents[2] / "docs" / "v6_governance_wp0" / "normative_schema_registry.md"


@lru_cache(maxsize=1)
def _schemas() -> dict[str, dict[str, Any]]:
    """Load the frozen/amended Draft-07 schemas used by runtime.

    The frozen pack's StudyAuthorization sample is tied to one 2,781-row
    dataset.  Runtime authorizations instead commit manifest-declared partition
    sizes, so only those three row-count fields are generalized here.  This is
    intentionally a runtime validation overlay; the frozen evidence pack itself
    remains unmodified.
    """
    schema_text = _registry_path().read_text(encoding="utf-8")
    blocks = re.findall(r"```json\s*(\{.*?\})\s*```", schema_text, re.DOTALL)
    schemas: dict[str, dict[str, Any]] = {}
    for block in blocks:
        parsed = json.loads(block)
        if "$schema" in parsed:
            schemas[parsed["title"]] = parsed
    schemas[_CONFIRMATION_FAILURE_RECEIPT_SCHEMA["title"]] = _CONFIRMATION_FAILURE_RECEIPT_SCHEMA
    authorization_partition_properties = schemas["StudyAuthorization"]["properties"]["partition_commitments"]["properties"]
    for field_name in ("search_rows", "confirmation_rows", "terminal_rows"):
        authorization_partition_properties[field_name] = {
            "type": "integer",
            "minimum": 0,
        }
    return schemas


@lru_cache(maxsize=1)
def _schema_registry() -> Registry:
    registry = Registry()
    for schema in _schemas().values():
        registry = registry.with_resource(schema["$id"], Resource.from_contents(schema))
    return registry


def _walk_identifier_fields(value: Any) -> Iterator[tuple[str, Any]]:
    if isinstance(value, dict):
        for key, nested_value in value.items():
            if key in ID_PATTERNS:
                yield key, nested_value
            yield from _walk_identifier_fields(nested_value)
    elif isinstance(value, list):
        for nested_value in value:
            yield from _walk_identifier_fields(nested_value)


def validate_payload(schema_name: str, payload: Any) -> None:
    """Refuse non-conforming governance data before it can be canonicalized or signed."""
    schema = _schemas().get(schema_name)
    if schema is None:
        raise SchemaValidationError(f"UNKNOWN_SCHEMA: {schema_name}")

    errors = sorted(
        jsonschema.Draft7Validator(schema, registry=_schema_registry()).iter_errors(payload),
        key=lambda error: list(error.absolute_path),
    )
    if errors:
        error = errors[0]
        location = ".".join(str(part) for part in error.absolute_path) or "payload"
        raise SchemaValidationError(f"{location}: {error.message}")

    for field_name, value in _walk_identifier_fields(payload):
        validate_identifier(field_name, value)
