#!/usr/bin/env python3
"""Create-only offline context with exact R21 wheel and source-script inventory."""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
from pathlib import Path
import shutil
import tempfile

from build_synthetic_context import build as build_accepted_source

HERE = Path(__file__).resolve().parent
FILES = ("Dockerfile.r21-selected-abi", "requirements-r21-selected-lock.txt",
         "synthetic_selected_abi_probe.py", "seccomp_exec_guard.py")


def build(wheelhouse: Path, out: Path, repo: Path, attestation: Path) -> dict[str, object]:
    if out.exists():
        raise FileExistsError(out)
    manifest = json.loads((HERE / "r21-wheel-manifest.json").read_text())
    rows = manifest["wheels"]
    if len(rows) != 15 or {p.name for p in wheelhouse.iterdir()} != {
        row["filename"] for row in rows.values()
    }:
        raise ValueError("wheel inventory differs from lock")
    for row in rows.values():
        name = row["filename"]
        if Path(name).name != name:
            raise ValueError("unsafe wheel name")
        path = wheelhouse / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size != row["size_bytes"]:
            raise ValueError("wheel file type or size mismatch")
        if hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]:
            raise ValueError("wheel hash mismatch")
    expected = ["# Selected Stage 2 non-fitting dependency candidate; VIXANA import still blocked."]
    expected += [f"{name}=={row['version']} --hash=sha256:{row['sha256']}"
                 for name, row in sorted(rows.items())]
    if (HERE / "requirements-r21-selected-lock.txt").read_text().splitlines() != expected:
        raise ValueError("hash lock differs from wheel manifest")
    out.mkdir(mode=0o700)
    (out / "wheelhouse").mkdir(mode=0o700)
    for row in rows.values():
        src = wheelhouse / row["filename"]
        dst = out / "wheelhouse" / row["filename"]
        shutil.copyfile(src, dst)
        if hashlib.sha256(dst.read_bytes()).hexdigest() != row["sha256"]:
            raise ValueError("copied wheel hash mismatch")
    for name in FILES:
        shutil.copyfile(HERE / name, out / ("Dockerfile" if name.startswith("Dockerfile.") else name))
    with tempfile.TemporaryDirectory(prefix="vixana-r21-source-") as temp:
        accepted = Path(temp) / "accepted"
        with contextlib.redirect_stdout(io.StringIO()):
            source_receipt = build_accepted_source(repo, attestation, accepted)
        shutil.copytree(accepted / "accepted-source", out / "accepted-source")
    return {"status": "HASHED_SELECTED_CONTEXT_ONLY", "wheel_count": len(rows),
            "wheel_bytes": sum(r["size_bytes"] for r in rows.values()),
            "accepted_source_files": source_receipt["source_files"],
            "accepted_commit": source_receipt["accepted_commit"]}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--wheelhouse", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--repo", type=Path, required=True)
    p.add_argument("--attestation", type=Path, required=True)
    args = p.parse_args()
    print(json.dumps(build(args.wheelhouse, args.out, args.repo, args.attestation), indent=2, sort_keys=True))
