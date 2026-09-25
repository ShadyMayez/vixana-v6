"""Unit tests for append-only sealed artifact writer infrastructure."""

from __future__ import annotations

import json
from pathlib import Path
import pytest

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.sealed_artifact import (
    SealedArtifactImmutabilityError,
    SealedArtifactIntegrityError,
    write_sealed_artifact,
)


def test_sealed_artifact_first_write_succeeds(tmp_path: Path) -> None:
    target = tmp_path / "artifact_v1.json"
    payload = {"key": "value", "count": 42}
    c_digest, f_sha = write_sealed_artifact(target, payload)

    assert target.is_file()
    assert c_digest == canonical_digest(payload)
    readback = json.loads(target.read_text(encoding="utf-8"))
    assert readback == payload


def test_sealed_artifact_second_write_same_path_fails(tmp_path: Path) -> None:
    target = tmp_path / "artifact_v1.json"
    payload = {"key": "value", "count": 42}
    write_sealed_artifact(target, payload)

    with pytest.raises(SealedArtifactImmutabilityError, match="SEALED_ARTIFACT_PATH_MUST_NEVER_BE_OVERWRITTEN"):
        write_sealed_artifact(target, {"key": "mutated", "count": 43})


def test_sealed_artifact_correction_writes_v2_path(tmp_path: Path) -> None:
    v1_path = tmp_path / "inventory_v1.json"
    v1_payload = {"version": 1, "items": ["a", "b"]}
    v1_digest, _ = write_sealed_artifact(v1_path, v1_payload)

    v2_path = tmp_path / "inventory_v2.json"
    v2_payload = {"version": 2, "items": ["a", "b", "c"]}
    v2_digest, _ = write_sealed_artifact(
        v2_path,
        v2_payload,
        supersedes_path=v1_path,
        supersedes_digest=v1_digest,
    )

    assert v2_path.is_file()
    v2_data = json.loads(v2_path.read_text(encoding="utf-8"))
    assert v2_data["supersedes_artifact_digest"] == v1_digest
    assert v2_data["supersedes_artifact_path"] == str(v1_path.resolve())


def test_sealed_artifact_predecessor_digest_remains_unchanged(tmp_path: Path) -> None:
    v1_path = tmp_path / "record_v1.json"
    v1_payload = {"record_id": "rec_001", "status": "PENDING"}
    v1_digest_before, v1_sha_before = write_sealed_artifact(v1_path, v1_payload)

    v2_path = tmp_path / "record_v2.json"
    v2_payload = {"record_id": "rec_001", "status": "RESOLVED"}
    write_sealed_artifact(
        v2_path,
        v2_payload,
        supersedes_path=v1_path,
        supersedes_digest=v1_digest_before,
    )

    # Verify v1 is strictly unchanged
    v1_data = json.loads(v1_path.read_text(encoding="utf-8"))
    assert canonical_digest(v1_data) == v1_digest_before
    assert v1_path.read_bytes() == json.dumps(v1_payload, indent=2, sort_keys=True).encode("utf-8") + b"\n"


def test_sealed_artifact_readback_digest_exact(tmp_path: Path) -> None:
    target = tmp_path / "exact_readback.json"
    payload = {"data": [1, 2, 3], "meta": {"owner": "test"}}
    c_digest, f_sha = write_sealed_artifact(target, payload)

    actual_bytes = target.read_bytes()
    import hashlib
    assert hashlib.sha256(actual_bytes).hexdigest() == f_sha
    assert canonical_digest(json.loads(actual_bytes.decode("utf-8"))) == c_digest


def test_sealed_artifact_simulated_crash_does_not_produce_valid_sealed_artifact(tmp_path: Path) -> None:
    target = tmp_path / "crashed_target.json"
    # Create a left-behind tmp file
    tmp_file = tmp_path / ".crashed_target.json.12345.sealed_tmp"
    tmp_file.write_text("partial corrupt content", encoding="utf-8")

    assert not target.exists()
    # A subsequent proper seal should still succeed and ignore/not be confused by unlinked temp files
    c_digest, _ = write_sealed_artifact(target, {"valid": True})
    assert target.is_file()
    assert canonical_digest(json.loads(target.read_text())) == c_digest
