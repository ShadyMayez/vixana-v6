#!/usr/bin/env python3
"""Check 339 alleged superseded origins against current Git blobs, without execution."""
from __future__ import annotations

import argparse
import csv
import hashlib
from pathlib import Path
import stat
import subprocess
import tarfile
import zipfile

from build_r30_register import regular_child, tree_blobs

FIELDS = ("ID", "Original Path", "Original SHA256", "Origin Hash Verified",
          "Current Tree Exact Byte Match", "Historical Git Object Present",
          "Matched Current Path", "Verified Disposition")


def origin_bytes(source: str, evidence_root: Path) -> bytes:
    if source.startswith("disk:"):
        path = regular_child(evidence_root, source[5:])
        if path is None:
            raise ValueError("missing or nonregular disk origin")
        return path.read_bytes()
    if not source.startswith("archive:") or "::" not in source:
        raise ValueError("unsupported origin")
    archive_name, member_name = source[8:].split("::", 1)
    path = regular_child(evidence_root, archive_name)
    if path is None:
        raise ValueError("missing or nonregular archive")
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            entries = [entry for entry in archive.infolist() if entry.filename == member_name]
            mode = stat.S_IFMT(entries[0].external_attr >> 16) if entries else 0
            if len(entries) != 1 or entries[0].is_dir() or mode not in (0, stat.S_IFREG):
                raise ValueError("nonunique or nonregular ZIP member")
            return archive.read(entries[0])
    with tarfile.open(path, "r:*") as archive:
        entries = [entry for entry in archive.getmembers() if entry.name == member_name]
        if len(entries) != 1 or not entries[0].isfile():
            raise ValueError("nonunique or nonregular tar member")
        stream = archive.extractfile(entries[0])
        if stream is None:
            raise ValueError("tar member unreadable")
        with stream:
            return stream.read()


def git_blob_id(data: bytes) -> str:
    return hashlib.sha1(b"blob " + str(len(data)).encode("ascii") + b"\0" + data).hexdigest()


def inspect(row: dict[str, str], evidence_root: Path, repo: Path,
            current_by_blob: dict[str, list[str]]) -> dict[str, str]:
    data = origin_bytes(row["Original Path"], evidence_root)
    expected_sha256 = row.get("SHA256", row.get("Original SHA256", ""))
    if hashlib.sha256(data).hexdigest() != expected_sha256:
        raise ValueError("origin hash mismatch: " + row["ID"])
    blob = git_blob_id(data)
    matches = current_by_blob.get(blob, [])
    exists = subprocess.run(["git", "-C", str(repo), "cat-file", "-e", blob + "^{blob}"],
                            capture_output=True).returncode == 0
    return dict(zip(FIELDS, (row["ID"], row["Original Path"], expected_sha256,
                             "yes", "yes" if matches else "no", "yes" if exists else "no",
                             ";".join(sorted(matches)),
                             "DUPLICATE_VERIFIED" if matches else "FUNCTIONAL_SUPERSESSION_UNPROVEN")))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--evidence-root", type=Path, required=True)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if subprocess.check_output(["git", "-C", str(args.repo), "rev-parse",
                                "--show-object-format"], text=True).strip() != "sha1":
        raise ValueError("only Git SHA-1 object repositories are supported")
    with args.catalog.open(newline="", encoding="utf-8") as stream:
        rows = [row for row in csv.DictReader(stream)
                if row["Integrated Status"] == "SUPERSEDED_BY_TRACKED"]
    if len(rows) != 339 or len({row["ID"] for row in rows}) != 339:
        raise ValueError("expected 339 unique alleged superseded records")
    current_by_blob: dict[str, list[str]] = {}
    for path, blob in tree_blobs(args.repo, "HEAD").items():
        current_by_blob.setdefault(blob, []).append(path)
    results = [inspect(row, args.evidence_root, args.repo, current_by_blob) for row in rows]
    with args.output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)
    print(f"rehash verified {len(results)} originals; exact current byte matches "
          f"{sum(row['Current Tree Exact Byte Match'] == 'yes' for row in results)}")


if __name__ == "__main__":
    main()
