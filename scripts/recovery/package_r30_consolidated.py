#!/usr/bin/env python3
"""Package committed R30 changes and bounded test logs without private inputs."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import stat
import subprocess
import zipfile

BASELINE = "f624a5a8d7247b741ed6757d573b2f00f6ff07a1"
PREFIXES = ("deploy/stage2/", "docs/engineering/recovery/", "scripts/recovery/",
            "tests/v6/", "tools/recovery/", "tools/release_engineering/",
            "vixana_commercial/")
LOGS = ("r30-normal.log", "r30-optimized.log", "r29-normal.log",
        "r29-optimized.log", "materializer-normal.log", "materializer-optimized.log")
MANIFEST = "SHA256SUMS.json"


def git(repo: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(repo), *args])


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def committed_payload(repo: Path) -> dict[str, bytes]:
    if git(repo, "diff", "--name-only", BASELINE, "HEAD", "--", "backend/automl/v6").strip():
        raise ValueError("protected V6 source changed since R29 baseline")
    changed = [p.decode("utf-8") for p in git(repo, "diff", "--name-only", "-z",
                                              BASELINE, "HEAD").split(b"\0") if p]
    if not changed or any(not path.startswith(PREFIXES) for path in changed):
        raise ValueError("unexpected changed path")
    payload: dict[str, bytes] = {}
    for path in changed:
        mode = git(repo, "ls-tree", "HEAD", "--", path).split(b" ", 1)[0]
        if mode not in (b"100644", b"100755"):
            raise ValueError("nonregular committed member: " + path)
        raw = git(repo, "show", f"HEAD:{path}")
        current = repo / path
        if current.is_symlink() or not current.is_file() or current.read_bytes() != raw:
            raise ValueError("committed worktree byte drift: " + path)
        payload[path] = raw
    return payload


def receipt(repo: Path, payload: dict[str, bytes]) -> dict[str, object]:
    register = list(csv.DictReader(payload["docs/engineering/recovery/R30_RECOVERY_REGISTER.csv"].decode().splitlines()))
    if len(register) != 2605 or len({row["ID"] for row in register}) != 2605:
        raise ValueError("register identity mismatch")
    counts = dict(sorted(Counter(row["Disposition"] for row in register).items()))
    if sum(counts.values()) != 2605:
        raise ValueError("register totals differ")
    return {"schema": "vixana.r30.consolidated-partial-receipt/1",
            "disposition": "PARTIAL__BACKLOG_OPEN",
            "baseline_commit": BASELINE,
            "head": git(repo, "rev-parse", "HEAD").decode().strip(),
            "tree": git(repo, "rev-parse", "HEAD^{tree}").decode().strip(),
            "branch": git(repo, "symbolic-ref", "--short", "HEAD").decode().strip(),
            "tracked_file_count": len(payload), "catalog_count": len(register),
            "register_dispositions": counts, "protected_v6_source_changed": False,
            "private_evidence_bytes_included": False}


def write_archive(repo: Path, logs: Path, output: Path) -> dict[str, object]:
    payload = committed_payload(repo)
    for name in LOGS:
        path = logs / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 5_000_000:
            raise ValueError("missing or unsafe bounded test log: " + name)
        payload["logs/" + name] = path.read_bytes()
    result = receipt(repo, payload)
    payload["R30_RECEIPT.json"] = (json.dumps(result, sort_keys=True, indent=2) + "\n").encode()
    payload["REPRODUCTION.md"] = (
        "# R30 consolidated partial evidence\n\n"
        "Extract in a disposable directory. Run `python scripts/recovery/package_r30_consolidated.py "
        "--verify PATH_TO_ZIP` for exact members, SHA-256 values, file types and ZIP integrity. "
        "The logs document normal/optimized `test_r30_*.py`, R29 admission and the detached "
        "materializer suite. The full origin-hash rebuild requires separate read-only access "
        "to the historical `.codex` evidence named in the register. No private source bytes "
        "or raw preservation inventories are packaged. R30 is explicitly partial.\n").encode()
    manifest = {name: sha(data) for name, data in sorted(payload.items())}
    payload[MANIFEST] = (json.dumps({"schema": "vixana.r30.sha256-manifest/1",
                                         "members": manifest}, sort_keys=True, indent=2) + "\n").encode()
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, data in sorted(payload.items()):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(info, data)
    return {**result, "zip_sha256": sha(output.read_bytes()), "zip_members": len(payload),
            "manifested_members": len(manifest), "zip_path": str(output)}


def verify_archive(path: Path) -> dict[str, object]:
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)) or MANIFEST not in names:
            raise ValueError("duplicate member or missing manifest")
        manifest = json.loads(archive.read(MANIFEST))
        rows = manifest["members"]
        if set(names) != set(rows) | {MANIFEST}:
            raise ValueError("archive member inventory differs")
        for member in archive.infolist():
            if member.is_dir() or stat.S_IFMT(member.external_attr >> 16) != stat.S_IFREG:
                raise ValueError("nonregular archive member")
            if member.filename != MANIFEST and sha(archive.read(member)) != rows[member.filename]:
                raise ValueError("member SHA-256 mismatch: " + member.filename)
        if archive.testzip() is not None:
            raise ValueError("ZIP integrity error")
        return {"zip_sha256": sha(path.read_bytes()), "zip_members": len(names),
                "manifested_members": len(rows), "verified": True}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path)
    parser.add_argument("--logs", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    if args.verify:
        print(json.dumps(verify_archive(args.verify), indent=2, sort_keys=True))
    elif args.repo and args.logs and args.out:
        print(json.dumps(write_archive(args.repo, args.logs, args.out), indent=2, sort_keys=True))
    else:
        parser.error("provide --verify ZIP or --repo ROOT --logs DIR --out ZIP")


if __name__ == "__main__":
    main()
