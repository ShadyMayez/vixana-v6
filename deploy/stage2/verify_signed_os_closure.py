#!/usr/bin/env python3
"""Fetch/verify signed Ubuntu snapshot indexes and reconcile package hashes."""

from __future__ import annotations

import argparse
import hashlib
import json
import lzma
from pathlib import Path
import subprocess
import urllib.request

SNAPSHOT = "20261016T000000Z"
BASE = f"https://snapshot.ubuntu.com/ubuntu/{SNAPSHOT}/dists/"
SUITES = ("noble", "noble-updates", "noble-security")
COMPONENTS = ("main", "universe")


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def fetch(directory: Path) -> None:
    if directory.exists():
        raise FileExistsError(directory)
    directory.mkdir(mode=0o700)
    for suite in SUITES:
        files = [("InRelease", f"{suite}-InRelease")]
        files += [(f"{component}/binary-amd64/Packages.xz",
                   f"{suite}-{component}-Packages.xz") for component in COMPONENTS]
        for suffix, name in files:
            with urllib.request.urlopen(BASE + suite + "/" + suffix, timeout=60) as response:
                if not response.url.startswith("https://snapshot.ubuntu.com/"):
                    raise ValueError("unexpected snapshot redirect")
                (directory / name).write_bytes(response.read())


def verify(directory: Path, keyring: Path, closure: Path) -> dict[str, object]:
    known: dict[tuple[str, str], set[str]] = {}
    receipts = []
    for suite in SUITES:
        signed = directory / f"{suite}-InRelease"
        proc = subprocess.run(["gpgv", "--keyring", str(keyring), str(signed)],
                              capture_output=True)
        if proc.returncode:
            raise ValueError(f"Ubuntu signature invalid for {suite}")
        release = signed.read_text()
        marker = release.find("\nSHA256:\n")
        if marker < 0:
            raise ValueError("signed release has no SHA256 stanza")
        expected: dict[str, tuple[str, int]] = {}
        for line in release[marker + len("\nSHA256:\n"):].splitlines():
            if not line.startswith(" "):
                break
            parts = line.split()
            if len(parts) == 3:
                expected[parts[2]] = (parts[0], int(parts[1]))
        for component in COMPONENTS:
            index = f"{component}/binary-amd64/Packages.xz"
            package_index = directory / f"{suite}-{component}-Packages.xz"
            raw = package_index.read_bytes()
            if (digest(raw), len(raw)) != expected.get(index):
                raise ValueError(f"{suite}/{component} package index hash mismatch")
            for stanza in lzma.decompress(raw).decode().split("\n\n"):
                fields = dict(line.split(": ", 1) for line in stanza.splitlines()
                              if ": " in line and not line.startswith(" "))
                if all(key in fields for key in ("Package", "Version", "SHA256")):
                    known.setdefault((fields["Package"], fields["Version"]), set()).add(fields["SHA256"])
            receipts.append({"suite": suite, "component": component,
                             "inrelease_sha256": digest(signed.read_bytes()),
                             "index_sha256": digest(raw), "signature_valid": True})
    installed = json.loads(closure.read_text())["packages"]
    missing = []
    for row in installed:
        name = row["package"].split(":")[0]
        if not set(row["artifact_sha256"]) & known.get((name, row["version"]), set()):
            missing.append({"package": row["package"], "version": row["version"]})
    return {"status": "SIGNED_SNAPSHOT_PACKAGE_HASHES_RECONCILED" if not missing else "INCOMPLETE",
            "snapshot": SNAPSHOT, "installed": len(installed),
            "matching_signed_artifact_hashes": len(installed) - len(missing),
            "missing": missing, "signed_indexes": receipts}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--fetch", type=Path)
    p.add_argument("--indexes", type=Path, required=True)
    p.add_argument("--keyring", type=Path, required=True)
    p.add_argument("--closure", type=Path, required=True)
    args = p.parse_args()
    if args.fetch:
        fetch(args.fetch)
    print(json.dumps(verify(args.indexes, args.keyring, args.closure), sort_keys=True, indent=2))
