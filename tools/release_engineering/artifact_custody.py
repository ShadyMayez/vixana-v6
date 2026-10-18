"""Bounded worker-output ingestion without trusting worker paths or digests."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import stat
from typing import Any


MAX_ARTIFACT_BYTES = 64 * 1024 * 1024
_ALLOWED_NAME = re.compile(r"fold_[012]_(?:predictions\.json|learned_state\.json|model\.joblib|response\.json)\Z")


def _open_private_directory(path: Path, *, owner_uid: int) -> int:
    if not path.is_absolute() or ".." in path.parts:
        raise PermissionError("Artifact directory path substituted")
    fd = os.open('/', os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        # Validate the same opened directories used for traversal, not lstat
        # path observations that could be substituted before a later open.
        for index, component in enumerate(('', *path.parts[1:])):
            if component:
                child = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                os.close(fd)
                fd = child
            info = os.fstat(fd)
            final = index == len(path.parts) - 1
            if final:
                if info.st_uid != owner_uid or stat.S_IMODE(info.st_mode) & 0o077:
                    raise PermissionError("Artifact directory is not private to its expected UID")
            elif info.st_uid not in (0, owner_uid) or stat.S_IMODE(info.st_mode) & 0o022:
                raise PermissionError("Artifact directory ancestor is untrusted")
        return fd
    except BaseException:
        os.close(fd)
        raise


def ingest_worker_artifact(*, staging_dir: Path, accepted_dir: Path,
                           name: str, worker_uid: int, supervisor_uid: int,
                           max_bytes: int = MAX_ARTIFACT_BYTES) -> dict[str, Any]:
    """Copy one staged regular file to a supervisor-only directory.

    Worker-authored hashes are ignored. Source is opened by fixed basename via
    a pinned dirfd with O_NOFOLLOW, read once within a strict byte cap, then
    copied to an O_EXCL supervisor-owned temp file and linked into place
    without replacing any prior accepted artifact.
    The caller must additionally verify its content with the frozen VIXANA
    scientific contracts before marking it accepted evidence.
    """
    if (type(name) is not str or not _ALLOWED_NAME.fullmatch(name)
            or type(worker_uid) is not int
            or type(supervisor_uid) is not int or worker_uid <= 0
            or supervisor_uid <= 0 or worker_uid == supervisor_uid
            or type(max_bytes) is not int or not 0 < max_bytes <= MAX_ARTIFACT_BYTES):
        raise PermissionError("Artifact ingest contract invalid")
    source_dir_fd = _open_private_directory(Path(staging_dir), owner_uid=worker_uid)
    try:
        accepted_dir_fd = _open_private_directory(Path(accepted_dir), owner_uid=supervisor_uid)
    except BaseException:
        os.close(source_dir_fd)
        raise
    try:
        source_fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                            dir_fd=source_dir_fd)
        try:
            before = os.fstat(source_fd)
            if (not stat.S_ISREG(before.st_mode) or before.st_uid != worker_uid
                    or before.st_nlink != 1 or before.st_size < 0
                    or before.st_size > max_bytes):
                raise PermissionError("Worker artifact type, owner, link count or size invalid")
            raw = bytearray()
            while len(raw) <= max_bytes:
                part = os.read(source_fd, min(1024 * 1024, max_bytes + 1 - len(raw)))
                if not part:
                    break
                raw.extend(part)
            after = os.fstat(source_fd)
            if (len(raw) > max_bytes or len(raw) != before.st_size
                    or (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
                    != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns)):
                raise PermissionError("Worker artifact changed during bounded intake")
        finally:
            os.close(source_fd)
        digest = hashlib.sha256(raw).hexdigest()
        temp_name = "." + name + "." + os.urandom(8).hex() + ".tmp"
        temp_fd = os.open(temp_name, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW,
                          0o600, dir_fd=accepted_dir_fd)
        try:
            if os.geteuid() == 0:
                os.fchown(temp_fd, supervisor_uid, -1)
            info = os.fstat(temp_fd)
            if info.st_uid != supervisor_uid or stat.S_IMODE(info.st_mode) != 0o600:
                raise PermissionError("Accepted artifact temp file is not supervisor-only")
            view = memoryview(raw)
            while view:
                written = os.write(temp_fd, view)
                if written <= 0:
                    raise OSError("Artifact copy made no progress")
                view = view[written:]
            os.fsync(temp_fd)
        except BaseException:
            os.unlink(temp_name, dir_fd=accepted_dir_fd)
            raise
        finally:
            os.close(temp_fd)
        try:
            # Never replace an earlier accepted artifact, even after a crash.
            try:
                os.stat(name, dir_fd=accepted_dir_fd, follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                raise PermissionError("Accepted artifact name already exists")
            os.link(temp_name, name, src_dir_fd=accepted_dir_fd,
                    dst_dir_fd=accepted_dir_fd, follow_symlinks=False)
            os.unlink(temp_name, dir_fd=accepted_dir_fd)
            os.fsync(accepted_dir_fd)
        except BaseException:
            try:
                os.unlink(temp_name, dir_fd=accepted_dir_fd)
            except FileNotFoundError:
                pass
            raise
        return {"name": name, "sha256": digest, "bytes": len(raw),
                "status": "COPIED_UNVERIFIED_SCIENCE"}
    finally:
        os.close(source_dir_fd)
        os.close(accepted_dir_fd)
