#!/usr/bin/env python3
"""Verify all OCI archive blob hashes and manifest/config references."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import tarfile


def attest(path: Path) -> dict[str, object]:
    content: dict[str, bytes] = {}
    blobs: dict[str, int] = {}
    with tarfile.open(path, "r") as archive:
        names = set()
        for member in archive:
            if member.name in names:
                raise ValueError("duplicate archive member")
            names.add(member.name)
            if member.isdir():
                continue
            if not member.isfile():
                raise ValueError("non-regular OCI archive member")
            stream = archive.extractfile(member)
            if stream is None:
                raise ValueError("missing member stream")
            hasher = hashlib.sha256()
            chunks = [] if member.name in ("index.json", "oci-layout") or member.size < 1024 * 1024 else None
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                hasher.update(chunk)
                if chunks is not None:
                    chunks.append(chunk)
            if member.name.startswith("blobs/sha256/"):
                if hasher.hexdigest() != member.name.removeprefix("blobs/sha256/"):
                    raise ValueError("OCI blob digest mismatch")
                blobs[member.name] = member.size
            if chunks is not None:
                content[member.name] = b"".join(chunks)
    if json.loads(content["oci-layout"]) != {"imageLayoutVersion": "1.0.0"}:
        raise ValueError("unknown OCI layout")
    index = json.loads(content["index.json"])
    if len(index["manifests"]) != 1:
        raise ValueError("expected exactly one image manifest")
    manifest_name = "blobs/" + index["manifests"][0]["digest"].replace(":", "/")
    manifest = json.loads(content[manifest_name])
    descriptors = [manifest["config"], *manifest["layers"]]
    for row in descriptors:
        name = "blobs/" + row["digest"].replace(":", "/")
        if blobs.get(name) != row["size"]:
            raise ValueError("referenced OCI blob missing or wrong size")
    config_name = "blobs/" + manifest["config"]["digest"].replace(":", "/")
    config = json.loads(content[config_name])
    archive_hash = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            archive_hash.update(chunk)
    return {"schema": "vixana.r21.oci-content-attestation/1",
            "archive_sha256": archive_hash.hexdigest(),
            "blob_count": len(blobs), "manifest_digest": index["manifests"][0]["digest"],
            "config_digest": manifest["config"]["digest"],
            "layer_digests": [row["digest"] for row in manifest["layers"]],
            "architecture": config["architecture"], "os": config["os"],
            "user": config["config"].get("User"),
            "entrypoint": config["config"].get("Entrypoint"),
            "status": "ALL_OCI_BLOBS_HASH_VERIFIED"}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("archive", type=Path)
    args = p.parse_args()
    print(json.dumps(attest(args.archive), sort_keys=True, indent=2))
