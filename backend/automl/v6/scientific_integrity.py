"""Shared integrity-stop classification for execution and agent recovery.

This module has no dependency on agents, search engines or model runtimes.
Existing stage-specific exceptions retain their public types while sharing a
marker that cannot be mistaken for a recoverable fit or proposal failure.
"""
from __future__ import annotations

from typing import Any


class ScientificIntegrityError(Exception):
    """An evidence/custody violation that must halt the affected search."""


def is_scientific_integrity_failure(failure: Any) -> bool:
    if isinstance(failure, ScientificIntegrityError):
        return True
    # Preserve the existing recovery policy for textual worker/remote errors.
    message = str(failure).upper()
    return any(token in message for token in (
        "OUTER_EVAL", "SPLIT_CUSTODY", "INCOMPLETE_OOF", "ROW_IDENTITY",
        "DIGEST_MISMATCH", "CORRUPTION", "RECIPE_MUTATION", "PROTOCOL_MISMATCH",
    ))
