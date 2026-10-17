#!/usr/bin/env python3
"""Produce an exact wheel inventory and hash lock without importing VIXANA."""

from __future__ import annotations

import argparse
from email.parser import Parser
import hashlib
import json
from pathlib import Path
import re
import zipfile

HERE = Path(__file__).resolve().parent
ACCEPTED_SIX = json.loads((HERE / "wheel_manifest.json").read_text())["wheels"]


def normalized(value: str) -> str:
    return re.sub(r"[-_.]+", "-", value).lower()


def make(wheelhouse: Path) -> dict[str, object]:
    wheels = sorted(wheelhouse.iterdir())
    if not wheels or any(not p.is_file() or p.is_symlink() or p.suffix != ".whl" for p in wheels):
        raise ValueError("wheelhouse must contain only regular wheel files")
    rows = {}
    for path in wheels:
        with zipfile.ZipFile(path) as archive:
            names = [n for n in archive.namelist() if n.endswith(".dist-info/METADATA")]
            if len(names) != 1:
                raise ValueError("ambiguous wheel metadata")
            metadata = Parser().parsestr(archive.read(names[0]).decode())
        name = normalized(metadata["Name"])
        if name in rows:
            raise ValueError("duplicate distribution " + name)
        raw = path.read_bytes()
        rows[name] = {"filename": path.name, "version": metadata["Version"],
                      "sha256": hashlib.sha256(raw).hexdigest(),
                      "size_bytes": len(raw),
                      "requires_dist": metadata.get_all("Requires-Dist", [])}
    for name, accepted in ACCEPTED_SIX.items():
        row = rows.get(normalized(name))
        if row is None or any(row[key] != accepted[key] for key in ("filename", "version", "sha256", "size_bytes")):
            raise ValueError("R20 accepted wheel changed: " + name)
    manifest = {"schema": "vixana.r21.selected-entrypoint-wheels/1",
                "scope": "stage2_execution_contract static entrypoint and deferred no-fit support",
                "complete_inventory": True, "wheel_count": len(rows), "wheels": rows}
    lock = ["# Selected Stage 2 non-fitting dependency candidate; VIXANA import still blocked."]
    lock.extend(f"{name}=={row['version']} --hash=sha256:{row['sha256']}"
                for name, row in sorted(rows.items()))
    (HERE / "requirements-r21-selected-lock.txt").write_text("\n".join(lock) + "\n")
    (HERE / "r21-wheel-manifest.json").write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n")
    return manifest


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--wheelhouse", type=Path, required=True)
    args = p.parse_args()
    result = make(args.wheelhouse)
    print(json.dumps({"wheel_count": result["wheel_count"],
                      "names": sorted(result["wheels"])}, sort_keys=True))
