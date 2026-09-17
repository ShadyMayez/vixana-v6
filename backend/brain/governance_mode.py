"""Resolve Brain V2 governance mode from request/context/env safely."""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any


GOVERNANCE_MODE_ENV = "VIXANA_BRAIN_V2_GOVERNANCE_MODE"
GOVERNANCE_MODE_KEYS = (
    "governance_mode",
    "governanceMode",
    "brain_v2_governance_mode",
    "enable_governance",
)


def resolve_governance_mode(source: Mapping[str, Any] | None = None, default: bool = True) -> bool:
    """Return whether Brain V2 governance checks should run.

    Priority is explicit request/context source, then environment, then default.
    Bad values never raise; they fall back to the next configured source.
    """

    source = source or {}
    for key in GOVERNANCE_MODE_KEYS:
        if key in source:
            parsed = _parse_bool(source.get(key))
            if parsed is not None:
                return parsed

    env_value = os.getenv(GOVERNANCE_MODE_ENV)
    parsed_env = _parse_bool(env_value)
    if parsed_env is not None:
        return parsed_env

    return bool(default)


def governance_mode_label(enabled: bool) -> str:
    return "On" if bool(enabled) else "Off"


def _parse_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if value is None:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if value == 1:
            return True
        if value == 0:
            return False
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"true", "1", "yes", "y", "on", "enabled", "enable"}:
            return True
        if normalized in {"false", "0", "no", "n", "off", "disabled", "disable"}:
            return False
    return None


__all__ = [
    "GOVERNANCE_MODE_ENV",
    "GOVERNANCE_MODE_KEYS",
    "governance_mode_label",
    "resolve_governance_mode",
]
