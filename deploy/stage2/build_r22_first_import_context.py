#!/usr/bin/env python3
"""Create a source-attested R22 launcher layer without importing VIXANA."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from analyze_v6_import_closure import analyze
from crosscheck_r17_import_matrix import crosscheck

COMMIT = "185f2add38055e91b4c76854456d249ce28a5e58"
TREE = "7fc4cc3461e41761e0b9ed0e7762d7d58ac155ab"
OCI_SHA256 = "4a94dd4007932bf2d9fd11f0b4054756e2227f4d084c498799ce8e1275a875a6"
WHEELHOUSE_SHA256 = "4a105fad656e7d6f6688cfa5687653dc656a674ad92c9a6227ff7614f8ad9065"
HERE = Path(__file__).resolve().parent


def sha256(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def verify_rows_against_git_tree(repo: Path, rows: list[dict[str, str]]) -> None:
    raw = subprocess.run(["git", "-C", str(repo), "ls-tree", "-r", "-z", COMMIT,
                          "--", "backend/automl/v6"],
                         check=True, capture_output=True).stdout
    actual: dict[str, tuple[str, str]] = {}
    for item in filter(None, raw.split(b"\0")):
        metadata, path = item.split(b"\t", 1)
        mode, kind, blob = metadata.decode().split()
        if kind != "blob":
            raise ValueError("accepted source tree has non-blob entry")
        actual[os.fsdecode(path)] = (mode, blob)
    expected = {row["path"]: (row["mode"], row["blob"]) for row in rows}
    if len(expected) != len(rows) or actual != expected:
        raise ValueError("source attestation path/blob/mode differs from accepted Git tree")


def build(repo: Path, attestation: Path, matrix: Path, oci: Path,
          wheelhouse: Path, out: Path) -> dict[str, object]:
    if out.exists():
        raise FileExistsError(out)
    if sha256(oci) != OCI_SHA256 or sha256(wheelhouse) != WHEELHOUSE_SHA256:
        raise ValueError("R21 immutable artifact SHA-256 mismatch")
    source = json.loads(attestation.read_text())
    if (source.get("commit"), source.get("tree"), len(source.get("files", []))) != (COMMIT, TREE, 2292):
        raise ValueError("full accepted source attestation mismatch")
    rows = [row for row in source["files"] if row["path"].startswith("backend/automl/v6/")]
    if len(rows) != 203:
        raise ValueError("accepted V6 source count changed")
    verify_rows_against_git_tree(repo, rows)
    graph = analyze(repo, "backend.automl.v6.canonical")
    with tempfile.NamedTemporaryFile(mode="w", prefix="r22-graph-", suffix=".json",
                                     dir=out.parent, delete=False) as stream:
        temporary_graph = Path(stream.name)
        json.dump(graph, stream)
    try:
        check = crosscheck(temporary_graph, matrix)
    finally:
        temporary_graph.unlink(missing_ok=True)
    if (graph["module_count"] != 6 or graph["eager_external_import_roots"] != ["rfc8785"] or
            graph["dynamic_import_sites"] != 0 or not check["all_statically_qualified"]):
        raise ValueError("first import static qualification changed")
    tree = subprocess.run(["git", "-C", str(repo), "rev-parse", COMMIT + "^{tree}"],
                          check=True, capture_output=True, text=True).stdout.strip()
    if tree != TREE:
        raise ValueError("accepted Git tree changed")
    # Rehash all source blobs independently of the archived SHA-256 rows.
    for row in rows:
        if row["mode"] not in ("100644", "100755") or ".." in Path(row["path"]).parts:
            raise ValueError("unsafe source row")
        raw = subprocess.run(["git", "-C", str(repo), "cat-file", "blob", row["blob"]],
                             check=True, capture_output=True).stdout
        if hashlib.sha256(raw).hexdigest() != row["sha256"]:
            raise ValueError("accepted source blob mismatch")
    out.mkdir(mode=0o700)
    manifest = {"schema": "vixana.r22.first-import-source-manifest/1",
                "commit": COMMIT, "tree": TREE,
                "files": [{key: row[key] for key in ("path", "mode", "sha256")}
                          for row in sorted(rows, key=lambda row: row["path"])]}
    manifest_path = out / "r22-source-manifest.json"
    manifest_path.write_text(json.dumps(manifest, sort_keys=True, separators=(",", ":")) + "\n")
    for name in ("Dockerfile.r22-first-import", "r22_first_import_launcher.py"):
        shutil.copyfile(HERE / name, out / ("Dockerfile" if name.startswith("Dockerfile.") else name))
    return {"status": "R22_CONTEXT_PREPARED_NO_VIXANA_IMPORT",
            "accepted_source_files": len(rows), "eager_modules": graph["module_count"],
            "all_r17_statically_qualified": check["all_statically_qualified"],
            "source_manifest_sha256": sha256(manifest_path),
            "launcher_sha256": sha256(out / "r22_first_import_launcher.py"),
            "oci_archive_sha256": OCI_SHA256, "wheelhouse_sha256": WHEELHOUSE_SHA256}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for key in ("repo", "attestation", "matrix", "oci", "wheelhouse", "out"):
        parser.add_argument("--" + key, type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(**vars(args)), indent=2, sort_keys=True))
