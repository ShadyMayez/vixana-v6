#!/usr/bin/env python3
"""Hash an explicit disposable container context; reject links and special files."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import stat


def manifest(root: Path) -> dict[str, object]:
    rows = []
    for path in sorted(root.rglob("*")):
        info = os.lstat(path)
        if stat.S_ISDIR(info.st_mode):
            continue
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("unsafe build-context member")
        hasher = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                hasher.update(chunk)
        rows.append({"path": path.relative_to(root).as_posix(),
                     "size": info.st_size, "mode": stat.S_IMODE(info.st_mode),
                     "sha256": hasher.hexdigest()})
    serialized = json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()
    return {"schema": "vixana.r21.build-context-manifest/1",
            "file_count": len(rows), "manifest_sha256": hashlib.sha256(serialized).hexdigest(),
            "files": rows}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("context", type=Path)
    args = p.parse_args()
    print(json.dumps(manifest(args.context), indent=2, sort_keys=True))
