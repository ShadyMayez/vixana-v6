"""Versioned, synthetic-only handoff to the authentic Ridge worker."""

from .handoff import (
    HANDOFF_SCHEMA,
    build_guarded_ridge_request,
    serialize_authentic_worker_request,
    validate_guarded_ridge_request,
)

__all__ = [
    "HANDOFF_SCHEMA",
    "build_guarded_ridge_request",
    "serialize_authentic_worker_request",
    "validate_guarded_ridge_request",
]
