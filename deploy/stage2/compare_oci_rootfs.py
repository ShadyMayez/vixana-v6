#!/usr/bin/env python3
"""Compare normalized exported root filesystems from two disposable OCI builds."""

from __future__ import annotations

import hashlib
import json
import subprocess
import tarfile


def inventory(image: str) -> tuple[str, dict[str, tuple[object, ...]]]:
    cid = subprocess.check_output(["podman", "create", image], text=True).strip()
    entries: dict[str, tuple[object, ...]] = {}
    proc = None
    try:
        proc = subprocess.Popen(["podman", "export", cid], stdout=subprocess.PIPE)
        if proc.stdout is None:
            raise RuntimeError("podman export has no stdout")
        with tarfile.open(fileobj=proc.stdout, mode="r|") as archive:
            for item in archive:
                path = item.name.removeprefix("./")
                if path in entries:
                    raise ValueError("duplicate OCI export path")
                digest = None
                if item.isfile():
                    stream = archive.extractfile(item)
                    if stream is None:
                        raise ValueError("missing regular file stream")
                    hasher = hashlib.sha256()
                    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                        hasher.update(chunk)
                    digest = hasher.hexdigest()
                entries[path] = (item.type.decode("ascii"), item.mode,
                                 item.uid, item.gid, item.linkname, digest)
        if proc.wait() != 0:
            raise RuntimeError("podman export failed")
    finally:
        if proc is not None and proc.poll() is None:
            proc.kill()
            proc.wait()
        subprocess.run(["podman", "rm", cid], check=True, capture_output=True)
    identity = hashlib.sha256(json.dumps(entries, sort_keys=True).encode()).hexdigest()
    return identity, entries


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("first")
    p.add_argument("second")
    args = p.parse_args()
    first, a = inventory(args.first)
    second, b = inventory(args.second)
    diffs = [path for path in sorted(a.keys() | b.keys()) if a.get(path) != b.get(path)]
    print(json.dumps({"first_rootfs_digest": first, "second_rootfs_digest": second,
                      "first_entries": len(a), "second_entries": len(b),
                      "different_paths": diffs[:100], "difference_count": len(diffs),
                      "material_equal": not diffs}, sort_keys=True, indent=2))
