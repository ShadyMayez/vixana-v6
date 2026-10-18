#!/usr/bin/env python3
"""Verify a complete wheel tar against a declared manifest without extraction."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import tarfile


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify(archive_path: Path, manifest_path: Path, expected_archive_sha256: str | None = None) -> dict[str, object]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    wheels = manifest["wheels"]
    if not manifest.get("complete_inventory") or not wheels or manifest["wheel_count"] != len(wheels):
        raise ValueError("manifest inventory is incomplete")
    expected: dict[str, dict[str, object]] = {}
    for row in wheels.values():
        name = row["filename"]
        if (not isinstance(name, str) or name in expected or Path(name).name != name
                or not name.endswith(".whl") or "/" in name or "\\" in name):
            raise ValueError("unsafe or duplicate wheel filename")
        expected[name] = row
    archive_digest = file_sha256(archive_path)
    if expected_archive_sha256 is not None and archive_digest != expected_archive_sha256:
        raise ValueError("archive hash mismatch")
    seen: set[str] = set()
    with tarfile.open(archive_path, mode="r:") as archive:
        for item in archive:
            name = item.name.removeprefix("./")
            if name in ("", ".") and item.isdir():
                continue
            if name not in expected or name in seen or not item.isfile():
                raise ValueError("unexpected, duplicate or nonregular archive member")
            row = expected[name]
            if item.size != row["size_bytes"]:
                raise ValueError("wheel size mismatch: " + name)
            stream = archive.extractfile(item)
            if stream is None:
                raise ValueError("wheel stream unavailable: " + name)
            digest = hashlib.sha256()
            with stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            if digest.hexdigest() != row["sha256"]:
                raise ValueError("wheel hash mismatch: " + name)
            seen.add(name)
    if seen != set(expected):
        raise ValueError("missing wheels: " + ", ".join(sorted(set(expected) - seen)))
    return {"schema": "vixana.stage2.wheelhouse-archive-verification/1",
            "archive_sha256": archive_digest, "wheel_count": len(seen),
            "exact_inventory": True, "extracted": False, "third_party_imports": False}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--archive-sha256")
    args = parser.parse_args()
    print(json.dumps(verify(args.archive, args.manifest, args.archive_sha256), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
