"""Deterministic Gate 5 upload and execution-input identities."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import BinaryIO, Iterable

from .canonical import canonical_digest


def digest_stream_preserving_position(stream: BinaryIO) -> str:
    position = stream.tell()
    hasher = hashlib.sha256()
    try:
        stream.seek(0)
        while chunk := stream.read(1024 * 1024):
            hasher.update(chunk)
    finally:
        stream.seek(position)
    return hasher.hexdigest()


def digest_path(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            hasher.update(chunk)
    return hasher.hexdigest()


def context_identities_digest(identities: Iterable[tuple[str, str]]) -> str:
    normalized = tuple(sorted((str(name), str(digest)) for name, digest in identities))
    return canonical_digest(normalized)


def context_paths_digest(paths: Iterable[Path]) -> str:
    return context_identities_digest((path.name, digest_path(path)) for path in paths)
