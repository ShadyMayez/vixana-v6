"""Canonical serialization helpers for immutable V6 engineering contracts."""

from __future__ import annotations

import hashlib
from dataclasses import fields, is_dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Mapping

import rfc8785


class CanonicalizationError(ValueError):
    """A value cannot be represented by the committed JSON contract."""


def to_primitive(value: Any) -> Any:
    """Convert supported immutable contract values to JSON primitives.

    The conversion is intentionally closed. In particular, arbitrary object
    ``repr`` output is never admitted into an identity digest.
    """

    if isinstance(value, Enum):
        return to_primitive(value.value)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Path):
        return str(value)
    if is_dataclass(value) and not isinstance(value, type):
        return {
            field.name: to_primitive(getattr(value, field.name))
            for field in fields(value)
        }
    if isinstance(value, Mapping):
        if not all(isinstance(key, str) for key in value):
            raise CanonicalizationError("canonical mappings require string keys")
        return {key: to_primitive(nested) for key, nested in value.items()}
    if isinstance(value, (tuple, list)):
        return [to_primitive(item) for item in value]
    raise CanonicalizationError(
        f"unsupported canonical value type: {type(value).__qualname__}"
    )


def canonical_bytes(value: Any) -> bytes:
    """Return RFC 8785 bytes for a supported V6 contract value."""

    try:
        return rfc8785.dumps(to_primitive(value))
    except (TypeError, ValueError) as exc:
        raise CanonicalizationError(str(exc)) from exc


def canonical_digest(value: Any) -> str:
    """Return the lowercase SHA-256 digest of canonical contract bytes."""

    return hashlib.sha256(canonical_bytes(value)).hexdigest()
