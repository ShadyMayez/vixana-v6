"""Test-only envelope from an already guarded, non-executing Science bridge result.

This module does not authorize fitting or turn a bridge result into a production receipt.
Object identity is checked here, while both objects still live in this process.
"""

from __future__ import annotations

import json
import re
from typing import Any

from scripts.successor_preparation.science_r5_1_execution_bridge_remediation1.contracts import (
    BridgeExecutionResult,
    BridgeStatus,
    FROZEN_CANDIDATE_ID,
    FROZEN_RECIPE_ID,
)


ATTESTATION_SCHEMA = "vixana.v6.no-fit-attestation/1"
_SHA = re.compile(r"[0-9a-f]{64}\Z")


def validate_attestation_envelope(envelope: Any) -> None:
    """Reject open-ended or oversized payloads before starting a child process."""
    if type(envelope) is not dict or set(envelope) != {
        "schema_version", "candidate_id", "recipe_id", "profile_digest", "program",
        "train_view", "val_view", "train_table_sha256", "val_table_sha256", "synthetic_only",
    }:
        raise ValueError("attestation envelope has unexpected fields")
    try:
        raw = json.dumps(envelope, allow_nan=False, separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ValueError("attestation envelope must contain finite JSON values") from exc
    if len(raw) > 3500:
        raise ValueError("attestation envelope exceeds 3500 bytes")
    if (envelope["schema_version"] != ATTESTATION_SCHEMA or envelope["synthetic_only"] is not True
            or envelope["candidate_id"] != FROZEN_CANDIDATE_ID
            or envelope["recipe_id"] != FROZEN_RECIPE_ID):
        raise ValueError("attestation candidate, recipe, or synthetic scope mismatch")
    for key in ("profile_digest", "train_table_sha256", "val_table_sha256"):
        if type(envelope[key]) is not str or not _SHA.fullmatch(envelope[key]):
            raise ValueError(f"invalid attestation {key}")
    if envelope["train_table_sha256"] == envelope["val_table_sha256"]:
        raise ValueError("train and validation table identities coincide")


def build_synthetic_attestation_request(
    result: BridgeExecutionResult, *, profile: Any,
) -> dict[str, Any]:
    """Bind a successful guarded bridge result to a bounded test-only request."""
    if (type(result) is not BridgeExecutionResult or not result.is_valid
            or result.status is not BridgeStatus.PROBE_SUCCESS
            or result.candidate_id != FROZEN_CANDIDATE_ID
            or result.program is None or result.train_feature_view is None
            or result.val_feature_view is None or result.boundary_record is None
            or result.compilation_result is None or not result.compilation_result.admitted):
        raise ValueError("only a successful guarded bridge result can be attested")
    record = result.boundary_record
    train, val = result.train_feature_view, result.val_feature_view
    if (record.train_view_id != id(train) or record.val_view_id != id(val)
            or record.genuine_fit_invoked or record.raw_tables_exposed or train is val):
        raise ValueError("guarded feature view identity or non-execution contract failed")
    if (train.program_digest != result.program.preprocessing_program_digest
            or val.program_digest != result.program.preprocessing_program_digest
            or train.pipeline_digest != val.pipeline_digest
            or train.feature_names != val.feature_names):
        raise ValueError("feature views are incompatible with the typed ModelingProgram")
    table_digests = result.details.get("table_digests", {})
    train_table_sha = table_digests.get("train_table_sha256")
    val_table_sha = table_digests.get("val_table_sha256")
    if (getattr(profile, "dataset_digest", None) != train_table_sha
            or getattr(profile, "digest", None) != result.details.get("profile_digest")
            or type(getattr(profile, "digest", None)) is not str):
        raise ValueError("profile is not bound to the verified training table")
    def view_record(view: Any, partition: str, table_sha: str) -> dict[str, Any]:
        return {
            "digest": view.digest,
            "rows": view.row_count,
            "features": view.feature_count,
            "program_digest": view.program_digest,
            "pipeline_digest": view.pipeline_digest,
            "feature_names": list(view.feature_names),
            "split_identity": f"{partition}:{table_sha}",
        }
    envelope = {
        "schema_version": ATTESTATION_SCHEMA,
        "candidate_id": FROZEN_CANDIDATE_ID,
        "recipe_id": FROZEN_RECIPE_ID,
        "profile_digest": profile.digest,
        "program": result.program.to_dict(),
        "train_view": view_record(train, "train", train_table_sha),
        "val_view": view_record(val, "validation", val_table_sha),
        "train_table_sha256": train_table_sha,
        "val_table_sha256": val_table_sha,
        "synthetic_only": True,
    }
    validate_attestation_envelope(envelope)
    return envelope
