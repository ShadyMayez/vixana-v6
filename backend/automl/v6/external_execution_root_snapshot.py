"""Explicit DEVELOPMENT_TEST capture of qualified /tmp execution evidence.

The ordinary repository artifact reader never accepts an external absolute path.
Original absolute custody identities are data in this sealed snapshot.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .canonical import canonical_digest
from .final_runtime_qualification_v2 import build_physical_fit_census_v1
from .final_scientific_specification import _ref, read_scientific_reference
from .physical_fit_provenance import census_physical_fits
from .sealed_artifact import require_no_symlink_components, write_sealed_artifact, fsync_parent_directory

SNAPSHOT_SCHEMA_V1 = "vixana.v6.external-execution-root-snapshot/1.0"
SNAPSHOT_NAMESPACE = Path("backend/outputs/successor_preparation")
MAX_FILE_BYTES = 2 * 1024 * 1024 * 1024
MAX_TREE_BYTES = 16 * 1024 * 1024 * 1024


def _approved_source(path: Path) -> Path:
    if not path.is_absolute() or ".." in path.parts or len(path.parts) < 3:
        raise ValueError("absolute qualification source root required")
    if path.parts[1] != "tmp" or not path.parts[2].startswith("vixana-") or path.parts[2] == "vixana-":
        raise ValueError("source outside approved /tmp/vixana- prefix")
    require_no_symlink_components(path)
    if not path.is_dir() or path.resolve(strict=True) != path:
        raise ValueError("source root must be an existing real directory")
    info = path.stat()
    if info.st_uid != os.getuid() or info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        raise ValueError("source owner/permissions invalid")
    return path


def _file_manifest(tree: Path) -> list[dict[str, Any]]:
    files: list[dict[str, Any]] = []
    total = 0
    for path in sorted(tree.rglob("*")):
        require_no_symlink_components(path)
        mode = path.lstat().st_mode
        if stat.S_ISDIR(mode):
            continue
        if not stat.S_ISREG(mode):
            raise ValueError("nonregular evidence entry")
        size = path.stat().st_size
        total += size
        if size > MAX_FILE_BYTES or total > MAX_TREE_BYTES:
            raise ValueError("execution evidence size ceiling")
        rel = path.relative_to(tree).as_posix()
        digest = hashlib.sha256()
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            opened = os.fstat(descriptor)
            if not stat.S_ISREG(opened.st_mode) or opened.st_size != size:
                raise ValueError("evidence entry changed during manifest scan")
            with os.fdopen(descriptor, "rb", closefd=False) as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
            finished = os.fstat(descriptor)
            if (opened.st_dev, opened.st_ino, opened.st_size, opened.st_mtime_ns, opened.st_ctime_ns) != (
                    finished.st_dev, finished.st_ino, finished.st_size,
                    finished.st_mtime_ns, finished.st_ctime_ns):
                raise ValueError("evidence entry mutated during manifest scan")
        finally:
            os.close(descriptor)
        files.append({"path": rel, "file_type": "REGULAR", "byte_size": size,
                      "raw_sha256": digest.hexdigest()})
    return files


def capture_external_execution_root(repo_root: Path, source_root: Path, *,
                                    capture_mode: str, step_id: str,
                                    snapshot_id: str | None = None) -> dict[str, str]:
    """Validate a live development tree, then publish an exclusive sealed copy."""
    if capture_mode != "DEVELOPMENT_TEST_QUALIFICATION":
        raise ValueError("explicit DEVELOPMENT_TEST qualification mode required")
    if type(step_id) is not str or re.fullmatch(r"(?:pre\d+|q1_r\d+)", step_id) is None:
        raise ValueError("safe qualification step namespace required")
    source = _approved_source(Path(source_root))
    repo = Path(repo_root).resolve(strict=True)
    require_no_symlink_components(repo)
    live = build_physical_fit_census_v1(source.parent, (source.name,))
    before = _file_manifest(source)
    if not before:
        raise ValueError("empty execution source")
    sid = snapshot_id or uuid.uuid4().hex
    if not sid or len(sid) > 64 or any(c not in "0123456789abcdef" for c in sid):
        raise ValueError("unsafe snapshot id")
    snapshot_base = SNAPSHOT_NAMESPACE / step_id / "execution_root_snapshots"
    storage = repo / snapshot_base / sid
    require_no_symlink_components(storage)
    storage.mkdir(parents=True, exist_ok=False)
    tree = storage / "tree"
    tree.mkdir()
    for entry in before:
        src = source / entry["path"]
        dst = tree / entry["path"]
        require_no_symlink_components(src)
        dst.parent.mkdir(parents=True, exist_ok=True)
        require_no_symlink_components(dst)
        source_stat_before = src.stat()
        source_fd = os.open(src, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            if not stat.S_ISREG(os.fstat(source_fd).st_mode):
                raise ValueError("source changed to nonregular file")
            destination_fd = os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(source_fd, "rb", closefd=False) as reader, os.fdopen(destination_fd, "wb") as writer:
                digest = hashlib.sha256()
                size = 0
                while chunk := reader.read(1024 * 1024):
                    size += len(chunk)
                    if size > MAX_FILE_BYTES:
                        raise ValueError("source file grew during capture")
                    writer.write(chunk)
                    digest.update(chunk)
                writer.flush()
                os.fsync(writer.fileno())
            after_stat = os.fstat(source_fd)
            if ((source_stat_before.st_dev, source_stat_before.st_ino, source_stat_before.st_size,
                 source_stat_before.st_mtime_ns, source_stat_before.st_ctime_ns) !=
                (after_stat.st_dev, after_stat.st_ino, after_stat.st_size,
                 after_stat.st_mtime_ns, after_stat.st_ctime_ns) or
                size != entry["byte_size"] or digest.hexdigest() != entry["raw_sha256"]):
                raise ValueError("source mutated during capture")
        finally:
            os.close(source_fd)
    if _file_manifest(source) != before or _file_manifest(tree) != before:
        raise ValueError("source/snapshot file manifest mismatch")
    if build_physical_fit_census_v1(source.parent, (source.name,)) != live:
        raise ValueError("live census changed during capture")
    summary = census_physical_fits((tree,), original_root=source)
    for key, value in summary.items():
        if live[key] != value:
            raise ValueError(f"detached census mismatch: {key}")
    fit_identity = [{"fit_identity": row["fit_identity"], "provenance_class": row["provenance_class"],
                     "purpose": row["purpose"], "terminal_outcome": row["terminal_outcome"]}
                    for row in live["fits"]]
    source_stat = source.stat()
    payload = {"schema_version": SNAPSHOT_SCHEMA_V1, "snapshot_id": sid,
               "capture_classification": "DEVELOPMENT_TEST", "source_root_kind": "QUALIFICATION_TMP",
               "source_absolute_root_identity": str(source),
               "capture_timestamp_utc": datetime.now(timezone.utc).isoformat(),
               "source_device": source_stat.st_dev, "source_inode": source_stat.st_ino,
               "files": before, "file_manifest_digest": canonical_digest(before),
               "live_census": live, "fit_identities": fit_identity,
               "capture_implementation_identity": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
               "tree_relative_path": (snapshot_base / sid / "tree").as_posix(),
               "nonconfirmatory": True, "scientific_authority": False}
    manifest = storage / "snapshot.json"
    digest, raw = write_sealed_artifact(manifest, payload)
    fsync_parent_directory(tree)
    return {"schema_version": SNAPSHOT_SCHEMA_V1,
            "path": manifest.relative_to(repo).as_posix(),
            "canonical_digest": digest, "raw_sha256": raw}


def verify_external_execution_root_snapshot(repo_root: Path, reference: dict[str, str]) -> dict[str, Any]:
    """Verify complete detached bytes and PRE13 reconciliation without /tmp."""
    _ref(reference, SNAPSHOT_SCHEMA_V1, "external execution snapshot")
    repo = Path(repo_root).resolve(strict=True)
    manifest_path = repo / reference["path"]
    if (manifest_path.name != "snapshot.json" or manifest_path.parent.parent.name != "execution_root_snapshots"
            or manifest_path.parent.parent.parent.parent != repo / SNAPSHOT_NAMESPACE
            or re.fullmatch(r"(?:pre\d+|q1_r\d+)", manifest_path.parent.parent.parent.name) is None):
        raise ValueError("snapshot outside preparation namespace")
    payload = read_scientific_reference(repo, reference)
    if set(payload) != {"schema_version", "snapshot_id", "capture_classification", "source_root_kind",
                        "source_absolute_root_identity", "capture_timestamp_utc", "source_device", "source_inode",
                        "files", "file_manifest_digest", "live_census", "fit_identities",
                        "capture_implementation_identity", "tree_relative_path", "nonconfirmatory", "scientific_authority"}:
        raise ValueError("snapshot schema fields mismatch")
    if payload["schema_version"] != SNAPSHOT_SCHEMA_V1 or payload["capture_classification"] != "DEVELOPMENT_TEST" or payload["source_root_kind"] != "QUALIFICATION_TMP" or payload["nonconfirmatory"] is not True or payload["scientific_authority"] is not False:
        raise ValueError("invalid snapshot authority/classification")
    sid = payload["snapshot_id"]
    snapshot_base = SNAPSHOT_NAMESPACE / manifest_path.parent.parent.parent.name / "execution_root_snapshots"
    if sid != manifest_path.parent.name or payload["tree_relative_path"] != (snapshot_base / sid / "tree").as_posix():
        raise ValueError("snapshot storage identity mismatch")
    source = Path(payload["source_absolute_root_identity"])
    if not source.is_absolute() or ".." in source.parts or source.parts[1] != "tmp" or not source.parts[2].startswith("vixana-"):
        raise ValueError("original source identity invalid")
    tree = repo / payload["tree_relative_path"]
    require_no_symlink_components(tree)
    if not tree.is_dir() or _file_manifest(tree) != payload["files"] or canonical_digest(payload["files"]) != payload["file_manifest_digest"]:
        raise ValueError("snapshot tree manifest mismatch")
    live = payload["live_census"]
    if live["execution_roots"] != [source.name]:
        raise ValueError("snapshot live root identity mismatch")
    if payload["fit_identities"] != [
        {"fit_identity": row["fit_identity"], "provenance_class": row["provenance_class"],
         "purpose": row["purpose"], "terminal_outcome": row["terminal_outcome"]}
        for row in live["fits"]
    ]:
        raise ValueError("snapshot fit identity manifest mismatch")
    from .final_runtime_qualification_v2 import (
        LEDGER_TERMINAL_SCHEMA, parse_physical_fit_census_v1, _source_record_digest,
    )
    from .physical_fit_provenance import parse_test_only_fit_record
    parse_physical_fit_census_v1(live)
    starts: set[str] = set()
    for row in live["fits"]:
        for phase in ("start", "finish"):
            ref = row[phase]
            path = Path(ref["path"])
            if not path.parts or path.parts[0] != source.name or ".." in path.parts:
                raise ValueError("snapshot provenance reference outside source")
            captured = tree / path.relative_to(source.name)
            require_no_symlink_components(captured)
            raw = captured.read_bytes()
            if hashlib.sha256(raw).hexdigest() != ref["raw_sha256"]:
                raise ValueError("snapshot provenance raw mismatch")
            item = json.loads(raw)
            if _source_record_digest(item) != ref["canonical_digest"]:
                raise ValueError("snapshot provenance canonical mismatch")
            if ref["schema_version"] != LEDGER_TERMINAL_SCHEMA:
                record = parse_test_only_fit_record(item, detached=True)
                if (record["fit_identity"] != row["fit_identity"]
                        or record["provenance_class"] != row["provenance_class"]
                        or record["purpose"] != row["purpose"]
                        or record["phase"] != {"start": "STARTED", "finish": "FINISHED"}[phase]
                        or (phase == "finish" and record["terminal_outcome"] != row["terminal_outcome"])):
                    raise ValueError("snapshot provenance row mismatch")
            if phase == "start":
                starts.add(row["fit_identity"])
    if len(starts) != len(live["fits"]):
        raise ValueError("snapshot fit identities mismatch")
    summary = census_physical_fits((tree,), original_root=source)
    if any(summary[key] != live[key] for key in summary):
        raise ValueError("detached physical census mismatch")
    if _file_manifest(tree) != payload["files"]:
        raise ValueError("snapshot changed during verification")
    return payload
