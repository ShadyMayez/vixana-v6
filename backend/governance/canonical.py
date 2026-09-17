"""The sole runtime RFC 8785 canonicalization path."""

from __future__ import annotations

from typing import Any

import rfc8785

from .identity import validate_payload


def canonicalize(payload: Any, schema_name: str) -> bytes:
    """Validate a governance payload, then return its RFC 8785 canonical bytes."""
    validate_payload(schema_name, payload)
    return rfc8785.dumps(payload)
