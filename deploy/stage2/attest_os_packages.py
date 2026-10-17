#!/usr/bin/env python3
"""Read-only installed Ubuntu package/version and signed-index hash inventory."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess


def main() -> dict[str, object]:
    installed = Path("/opt/r21-os-packages.tsv").read_text().splitlines()
    rows = []
    for line in installed:
        name, version = line.split("\t", 1)
        # apt-cache returns signed-index data cached by the immutable snapshot
        # build.  The base image's preinstalled entries may have no matching
        # index artifact; those remain bound only by the pinned base manifest.
        proc = subprocess.run(["apt-cache", "show", f"{name}={version}"],
                              capture_output=True, text=True)
        matches = []
        if proc.returncode == 0:
            for stanza in proc.stdout.split("\n\n"):
                fields = dict(line.split(": ", 1) for line in stanza.splitlines()
                              if ": " in line and not line.startswith(" "))
                if fields.get("Version") == version and fields.get("SHA256"):
                    matches.append(fields["SHA256"])
        rows.append({"package": name, "version": version,
                     "artifact_sha256": sorted(set(matches))})
    sources = Path("/etc/apt/sources.list.d/ubuntu.sources").read_bytes()
    return {"schema": "vixana.r21.os-package-closure/1",
            "source_sha256": hashlib.sha256(sources).hexdigest(),
            "installed_count": len(rows),
            "artifact_hash_covered_count": sum(bool(r["artifact_sha256"]) for r in rows),
            "packages": rows}


if __name__ == "__main__":
    print(json.dumps(main(), sort_keys=True, indent=2))
