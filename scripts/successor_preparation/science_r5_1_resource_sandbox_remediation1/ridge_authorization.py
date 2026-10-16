"""Exact-request Ridge authorization; verification never issues owner approval.

The project owner must separately supply the subject digest and provision the
canonical approval record. A local digest binds content but does not authenticate
the human who provisioned that record.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from pathlib import Path
from typing import Any

from scripts.successor_preparation.science_r5_1_guarded_ridge_smoke_handoff1.handoff import (
    authentic_worker_request_bytes, validate_guarded_ridge_request,
)
from scripts.successor_preparation.science_r5_1_execution_bridge_remediation1.contracts import (
    EXPECTED_MODULE_SHA256, FROZEN_CANDIDATE_ID, FROZEN_RECIPE_ID,
)
from scripts.successor_preparation.unified_repo_binding_v1 import (
    BINDING_VERSION, EXPECTED_SCIENCE_SOURCE_SHA256, EXPECTED_UNIFIED_GIT_HEAD,
    UNIFIED_REPO_ROOT, verify_science_source_files,
)
from .contracts import SandboxPolicy


SCHEMA = "vixana.v6.ridge.exact_request_authorization/1"
EXPERIMENT_ID = "VIXANA_V6_CODEX_FIRST_GUARDED_RIDGE_SMOKE1"
WORKER_PRIVATE_DIR = Path("/tmp/vixana_ridge_smoke1")
DOMAIN = b"vixana.v6.ridge.authorization-subject/1\x00"
APPROVAL_FIELDS = {"schema_version", "experiment_id", "authorization_id", "subject_sha256", "decision"}


def canonical_bytes(value: dict[str, Any]) -> bytes:
    """UTF-8 JSON with sorted keys, no whitespace or non-finite numbers."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")


def _digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def subject_digest(subject: dict[str, Any]) -> str:
    return _digest(DOMAIN + canonical_bytes(subject))


def build_subject(request: dict[str, Any], authorization_id: str,
                  policy: SandboxPolicy | None = None) -> dict[str, Any]:
    """Derive the entire subject from verified inputs; never accept caller fields."""
    if type(authorization_id) is not str or not re.fullmatch(
        r"VIXANA_V6_RIDGE_SMOKE_[A-Za-z0-9_-]{1,64}", authorization_id,
    ):
        raise PermissionError("invalid Ridge authorization ID")
    validate_guarded_ridge_request(request)
    policy = policy or SandboxPolicy()
    policy.validate()
    source_ok, source_reason = verify_science_source_files()
    if not source_ok:
        raise PermissionError(source_reason)
    for relative, expected in EXPECTED_SCIENCE_SOURCE_SHA256.items():
        path = UNIFIED_REPO_ROOT / relative
        if not path.is_file() or _digest(path.read_bytes()) != expected:
            raise PermissionError(f"changed reviewed source: {relative}")
    worker = UNIFIED_REPO_ROOT / "backend/automl/v6/modeling_worker_child.py"
    if _digest(worker.read_bytes()) != EXPECTED_MODULE_SHA256["backend.automl.v6.modeling_worker_child"]:
        raise PermissionError("changed authentic worker source")
    source_hashes = dict(sorted(EXPECTED_SCIENCE_SOURCE_SHA256.items()))
    source_hashes["backend/automl/v6/modeling_worker_child.py"] = _digest(worker.read_bytes())
    source_hashes["scripts/successor_preparation/unified_repo_binding_v1.py"] = _digest(
        (UNIFIED_REPO_ROOT / "scripts/successor_preparation/unified_repo_binding_v1.py").read_bytes()
    )
    subject = {
        "schema_version": SCHEMA,
        "experiment_id": EXPERIMENT_ID,
        "authorization_id": authorization_id,
        "guarded_request_sha256": _digest(canonical_bytes(request)),
        "worker_request_sha256": _digest(authentic_worker_request_bytes(request, WORKER_PRIVATE_DIR)),
        "candidate_id": FROZEN_CANDIDATE_ID,
        "recipe_id": FROZEN_RECIPE_ID,
        "profile_digest": request["profile_digest"],
        "train_table_sha256": request["train_table_sha256"],
        "val_table_sha256": request["val_table_sha256"],
        "train_view_digest": request["attestation"]["train_view"]["digest"],
        "val_view_digest": request["attestation"]["val_view"]["digest"],
        "reviewed_git_head": EXPECTED_UNIFIED_GIT_HEAD,
        "source_binding_version": BINDING_VERSION,
        "source_sha256": source_hashes,
        "resource_policy": {
            "timeout_seconds": policy.timeout_seconds,
            "memory_delta_bytes": policy.memory_delta_bytes,
            "memory_swap_max_bytes": policy.memory_swap_max_bytes,
            "initial_cap_bytes": policy.initial_conservative_cap_bytes,
            "writable_mount_bytes": {
                "/": policy.root_tmpfs_bytes, "/dev": policy.dev_tmpfs_bytes,
                "/run": policy.run_tmpfs_bytes, "/tmp": policy.tmp_tmpfs_bytes,
            },
            "tasks_max": policy.tasks_max,
            "cpu_only": True,
            "network_disabled": True,
        },
        "max_learner_fits": 1,
        "synthetic_only": True,
    }
    return subject


def _unique_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise PermissionError("duplicate authorization record key")
        result[key] = value
    return result


def verify_approval(subject: dict[str, Any], approval_path: Path,
                    *, dirfd: int | None = None) -> None:
    """Verify a separately provisioned, exact canonical owner-decision record."""
    try:
        fd = (os.open(approval_path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC,
                      dir_fd=dirfd) if dirfd is not None else
              os.open(approval_path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC))
    except OSError as exc:
        raise PermissionError("owner approval record is missing or unsafe") from exc
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_size > 2048 or info.st_size == 0
                or info.st_uid != os.getuid() or info.st_mode & 0o022):
            raise PermissionError("invalid owner approval record")
        raw = os.read(fd, 2049)
    finally:
        os.close(fd)
    try:
        record = json.loads(raw.decode("ascii"), object_pairs_hook=_unique_pairs)
    except (UnicodeError, ValueError) as exc:
        raise PermissionError("invalid owner approval JSON") from exc
    if type(record) is not dict or set(record) != APPROVAL_FIELDS or raw != canonical_bytes(record):
        raise PermissionError("owner approval record is noncanonical or incomplete")
    expected = {
        "schema_version": SCHEMA, "experiment_id": EXPERIMENT_ID,
        "authorization_id": subject["authorization_id"],
        "subject_sha256": subject_digest(subject), "decision": "APPROVED",
    }
    if record != expected:
        raise PermissionError("owner approval does not bind this exact subject")


def claim_once(subject: dict[str, Any], permit_dir: Path, allowed_root: Path) -> None:
    """Reserve the entire experiment, regardless of ID, before any fit-capable launch."""
    if (not allowed_root.is_dir() or allowed_root.is_symlink()
            or not permit_dir.is_dir() or not permit_dir.resolve().is_relative_to(allowed_root.resolve())):
        raise PermissionError("permit directory is missing or outside trusted storage")
    for path in (permit_dir, *permit_dir.parents):
        if path == allowed_root.parent:
            break
        if path.is_symlink():
            raise PermissionError("permit storage contains a symlink")
    if permit_dir.is_symlink():
        raise PermissionError("permit directory is missing or unsafe")
    dirfd = os.open(permit_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        verify_approval(subject, permit_dir / "owner_approval.json", dirfd=dirfd)
        marker = EXPERIMENT_ID + ".used"
        try:
            fd = os.open(marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW,
                         0o600, dir_fd=dirfd)
        except FileExistsError as exc:
            raise PermissionError("Ridge experiment permit already consumed") from exc
        try:
            os.write(fd, canonical_bytes({"authorization_id": subject["authorization_id"],
                                          "subject_sha256": subject_digest(subject)}))
            os.fsync(fd)
        finally:
            os.close(fd)
        os.fsync(dirfd)
    finally:
        os.close(dirfd)
