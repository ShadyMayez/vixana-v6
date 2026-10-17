#!/usr/bin/env python3
"""Acquire a CA bootstrap .deb from a signed, dated Ubuntu archive snapshot.

The base Ubuntu image lacks CA roots.  This fetch is performed on the host and
verified against the Ubuntu-signed InRelease before being copied into a build.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import lzma
from pathlib import Path
import re
import subprocess
import urllib.request

SNAPSHOT = "20261016T000000Z"
BASE = f"https://snapshot.ubuntu.com/ubuntu/{SNAPSHOT}/"
PACKAGE_INDEX = "main/binary-amd64/Packages.xz"


def download(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=60) as response:
        if response.url.startswith("https://snapshot.ubuntu.com/") is False:
            raise ValueError("unexpected redirect")
        return response.read()


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def acquire(keyring: Path, out: Path) -> dict[str, object]:
    if out.exists():
        raise FileExistsError(out)
    out.mkdir(mode=0o700)
    release = download(BASE + "dists/noble/InRelease")
    (out / "InRelease").write_bytes(release)
    result = subprocess.run(
        ["gpgv", "--keyring", str(keyring), str(out / "InRelease")],
        capture_output=True, text=True,
    )
    if result.returncode:
        raise ValueError("Ubuntu InRelease signature failed: " + result.stderr)
    lines = release.decode().splitlines()
    in_sha = False
    expected = None
    for line in lines:
        if line == "SHA256:":
            in_sha = True
            continue
        if in_sha and not line.startswith(" "):
            break
        if in_sha:
            fields = line.split()
            if len(fields) == 3 and fields[2] == PACKAGE_INDEX:
                expected = (fields[0], int(fields[1]))
                break
    if expected is None:
        raise ValueError("signed release omits package index")
    index = download(BASE + "dists/noble/" + PACKAGE_INDEX)
    if (sha(index), len(index)) != expected:
        raise ValueError("package index differs from signed release")
    (out / "Packages.xz").write_bytes(index)
    entries = lzma.decompress(index).decode().split("\n\n")
    matches = []
    for entry in entries:
        fields = dict(re.findall(r"^([A-Za-z0-9-]+): (.+)$", entry, flags=re.M))
        if fields.get("Package") == "ca-certificates" and fields.get("Architecture") == "all":
            matches.append(fields)
    if len(matches) != 1:
        raise ValueError("ambiguous CA package")
    pkg = matches[0]
    filename = pkg["Filename"]
    if not filename.startswith("pool/main/") or ".." in Path(filename).parts:
        raise ValueError("unexpected package path")
    raw = download(BASE + filename)
    if sha(raw) != pkg["SHA256"] or len(raw) != int(pkg["Size"]):
        raise ValueError("CA package differs from signed index")
    deb = Path(filename).name
    (out / deb).write_bytes(raw)
    receipt = {
        "snapshot": SNAPSHOT,
        "signed_release_sha256": sha(release),
        "package_index_sha256": sha(index),
        "ca_package": deb,
        "ca_version": pkg["Version"],
        "ca_sha256": sha(raw),
        "signature_verified": True,
    }
    (out / "receipt.json").write_text(json.dumps(receipt, sort_keys=True, indent=2) + "\n")
    return receipt


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--keyring", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    print(json.dumps(acquire(args.keyring, args.out), sort_keys=True, indent=2))
