"""Append-only sealed artifact writer infrastructure for Gate 6.

Enforces:
- SEALED_ARTIFACT_PATH_MUST_NEVER_BE_OVERWRITTEN
- Exclusive create semantics (O_CREAT | O_EXCL / os.link)
- File and directory-level fsync durability
- Cryptographic readback digest verification
- Explicit versioned superseding lineage
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from .canonical import canonical_digest


class SealedArtifactImmutabilityError(FileExistsError):
    """Raised when an attempt is made to overwrite or re-seal an existing artifact."""


class SealedArtifactIntegrityError(ValueError):
    """Raised when readback verification fails on a newly sealed artifact."""


def require_no_symlink_components(path: Path) -> None:
    """Reject a path whose existing target or parent is a symlink."""
    absolute = path.absolute()
    for component in (absolute, *absolute.parents):
        if component.is_symlink():
            raise ValueError(f"symlink in sealed artifact path: {component}")


def fsync_parent_directory(path: Path) -> None:
    """Durably publish a new directory entry or raise an error."""
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    directory_fd = os.open(path, flags)
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


def publish_temp_file_exclusive(temporary: Path, target: Path) -> str:
    """Fsync and publish an already written same-directory binary file once."""
    temporary = temporary.absolute()
    target = target.absolute()
    require_no_symlink_components(temporary)
    require_no_symlink_components(target)
    if temporary.parent != target.parent:
        raise ValueError("temporary and target must share a directory")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(temporary, flags)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    os.link(temporary, target)
    fsync_parent_directory(target.parent)
    digest = hashlib.sha256()
    with target.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_sealed_artifact(
    path: Path | str,
    payload: dict[str, Any],
    *,
    indent: int = 2,
    supersedes_path: Path | str | None = None,
    supersedes_digest: str | None = None,
) -> tuple[str, str]:
    """Atomically writes an immutable sealed JSON artifact with readback verification.

    Returns:
        tuple[canonical_payload_digest, file_sha256]

    Raises:
        SealedArtifactImmutabilityError: If the target path already exists.
        SealedArtifactIntegrityError: If readback digest does not match.
        ValueError: If superseding parameters are inconsistent.
    """
    target = Path(path).absolute()
    require_no_symlink_components(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    require_no_symlink_components(target)

    if target.exists():
        raise SealedArtifactImmutabilityError(
            f"SEALED_ARTIFACT_PATH_MUST_NEVER_BE_OVERWRITTEN: {target}"
        )

    # Validate superseding lineage if provided
    effective_payload = dict(payload)
    if supersedes_path is not None or supersedes_digest is not None:
        if supersedes_path is None or supersedes_digest is None:
            raise ValueError(
                "Both supersedes_path and supersedes_digest must be provided together"
            )
        s_path = Path(supersedes_path).resolve()
        if not s_path.is_file():
            raise FileNotFoundError(f"Superseded artifact does not exist: {s_path}")
        s_content = json.loads(s_path.read_text(encoding="utf-8"))
        actual_s_digest = canonical_digest(s_content)
        if actual_s_digest != supersedes_digest:
            raise SealedArtifactIntegrityError(
                f"Superseded artifact digest mismatch: expected {supersedes_digest}, got {actual_s_digest}"
            )
        effective_payload["supersedes_artifact_path"] = str(s_path)
        effective_payload["supersedes_artifact_digest"] = supersedes_digest

    expected_canonical = canonical_digest(effective_payload)

    # Write through temporary file in the same directory to allow atomic link
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=target.parent,
            prefix=f".{target.name}.",
            suffix=".sealed_tmp",
            delete=False,
        ) as handle:
            temporary = Path(handle.name)
            json.dump(effective_payload, handle, indent=indent, sort_keys=True, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())

        # Atomic link ensures exclusive creation; fails with FileExistsError if target exists
        try:
            os.link(temporary, target)
        except FileExistsError as exc:
            raise SealedArtifactImmutabilityError(
                f"SEALED_ARTIFACT_PATH_MUST_NEVER_BE_OVERWRITTEN: {target}"
            ) from exc

        fsync_parent_directory(target.parent)

        # Readback verification
        readback_bytes = target.read_bytes()
        file_sha256 = hashlib.sha256(readback_bytes).hexdigest()
        readback_data = json.loads(readback_bytes.decode("utf-8"))
        actual_canonical = canonical_digest(readback_data)

        if actual_canonical != expected_canonical:
            # Emergency purge if corrupted before return
            target.unlink(missing_ok=True)
            raise SealedArtifactIntegrityError(
                f"Readback canonical digest mismatch: expected {expected_canonical}, got {actual_canonical}"
            )

        return actual_canonical, file_sha256

    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
