"""Fail-closed offline staging for the verified Stage 2 release bundle.

This module never provisions a VM, changes system configuration, starts a
service, or accesses a protected journal.  It turns already-authorized bytes
into an inert staging tree and constructs the two manifests required by the
inactive deployment preflight.
"""
from __future__ import annotations

import hashlib
from io import BytesIO
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import tarfile
from typing import Any, Iterable

from backend.automl.v6.canonical import canonical_bytes

from .stage2_release_archive import (
    APPROVED_PATHS, EXPECTED_ARCHIVE_SHA256, MAX_MEMBER_BYTES,
    verify_release_archive_evidence,
)


SOURCE_MANIFEST_SCHEMA = 'vixana.stage2.installed-source-manifest/1'
DEPENDENCY_MANIFEST_SCHEMA = 'vixana.stage2.installed-dependency-manifest/1'
TRANSFER_MANIFEST_SCHEMA = 'vixana.stage2.inactive-transfer-manifest/1'
MAX_ARCHIVE_BYTES = 64 * 1024 * 1024
MAX_EVIDENCE_BYTES = 2 * 1024 * 1024
MAX_TRANSFER_ARTIFACT_BYTES = 256 * 1024 * 1024
REQUIRED_TRANSFER_ROLES = (
    'release_archive', 'archive_verifier', 'archive_evidence',
    'source_manifest', 'dependency_manifest', 'requirements_lock',
    'rfc8785_wheel',
)
_HEX64 = re.compile(r'[0-9a-f]{64}\Z')
_PACKAGE = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z')
_VERSION = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.+!-]{0,127}\Z')


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise PermissionError('duplicate release evidence field')
        result[key] = value
    return result


def _bounded_regular_bytes(path: Path, limit: int, *, allow_empty: bool = False) -> bytes:
    path = Path(path)
    parent_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=parent_fd)
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                    or not 0 <= info.st_size <= limit
                    or (info.st_size == 0 and not allow_empty)):
                raise PermissionError('release input metadata or size invalid')
            output = bytearray()
            while len(output) <= limit:
                block = os.read(fd, min(65_536, limit + 1 - len(output)))
                if not block:
                    return bytes(output)
                output.extend(block)
            raise PermissionError('release input exceeds bound')
        finally:
            os.close(fd)
    finally:
        os.close(parent_fd)


def _bounded_regular_bytes_at(parent_fd: int, name: str, limit: int) -> bytes:
    """Read one basename relative to an already pinned directory descriptor."""
    if PurePosixPath(name).name != name:
        raise PermissionError('release input basename required')
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=parent_fd)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or not 0 < info.st_size <= limit):
            raise PermissionError('release input metadata or size invalid')
        output = bytearray()
        while len(output) <= limit:
            block = os.read(fd, min(65_536, limit + 1 - len(output)))
            if not block:
                return bytes(output)
            output.extend(block)
        raise PermissionError('release input exceeds bound')
    finally:
        os.close(fd)


def source_manifest_bytes(evidence: dict[str, Any]) -> bytes:
    """Construct the installed-source manifest from verified archive evidence."""
    artifact = evidence.get('artifact') if type(evidence) is dict else None
    members = evidence.get('members') if type(evidence) is dict else None
    recipe = evidence.get('recipe') if type(evidence) is dict else None
    if (type(artifact) is not dict or type(members) is not list
            or type(recipe) is not dict or len(members) != len(APPROVED_PATHS)
            or artifact.get('sha256') != EXPECTED_ARCHIVE_SHA256
            or artifact.get('member_count') != len(APPROVED_PATHS)
            or recipe.get('source_commit') is None or recipe.get('source_tree') is None):
        raise PermissionError('complete archive evidence required for source manifest')
    rows = []
    for expected_path, row in zip(APPROVED_PATHS, members, strict=True):
        if (type(row) is not dict or row.get('path') != expected_path
                or row.get('archive_mode') not in ('0644', '0755')
                or type(row.get('size')) is not int or not 0 <= row['size'] <= MAX_MEMBER_BYTES
                or type(row.get('sha256')) is not str
                or _HEX64.fullmatch(row['sha256']) is None):
            raise PermissionError('invalid source manifest member evidence')
        rows.append({key: row[key] for key in ('path', 'archive_mode', 'size', 'sha256')})
    value = {
        'schema': SOURCE_MANIFEST_SCHEMA,
        'source_commit': recipe['source_commit'],
        'source_tree': recipe['source_tree'],
        'archive_sha256': artifact['sha256'],
        'members': rows,
    }
    return canonical_bytes(value) + b'\n'


def dependency_manifest_bytes(*, python_sha256: str,
                              packages: Iterable[dict[str, Any]]) -> bytes:
    """Bind the installed interpreter and exact offline distribution artifacts."""
    if type(python_sha256) is not str or _HEX64.fullmatch(python_sha256) is None:
        raise PermissionError('exact deployed interpreter digest required')
    rows = []
    for row in packages:
        if (type(row) is not dict or set(row) != {'name', 'version', 'artifact', 'sha256'}
                or type(row['name']) is not str or _PACKAGE.fullmatch(row['name']) is None
                or type(row['version']) is not str or _VERSION.fullmatch(row['version']) is None
                or type(row['artifact']) is not str
                or PurePosixPath(row['artifact']).name != row['artifact']
                or type(row['sha256']) is not str or _HEX64.fullmatch(row['sha256']) is None):
            raise PermissionError('invalid dependency artifact identity')
        rows.append(dict(row))
    rows.sort(key=lambda item: item['name'].lower())
    if ([item['name'].lower().replace('_', '-') for item in rows]
            != ['cryptography', 'rfc8785']):
        raise PermissionError('exact cryptography and rfc8785 artifacts required')
    return canonical_bytes({
        'schema': DEPENDENCY_MANIFEST_SCHEMA,
        'python_sha256': python_sha256,
        'packages': rows,
    }) + b'\n'


def verify_transfer_bundle(root: Path, manifest: dict[str, Any]) -> dict[str, Any]:
    """Verify the complete seven-role offline bundle without executing any member."""
    root = Path(root)
    try:
        root_info = root.lstat()
    except OSError as exc:
        raise PermissionError('transfer root unavailable') from exc
    if not stat.S_ISDIR(root_info.st_mode) or root.is_symlink():
        raise PermissionError('transfer root must be a real directory')
    if (type(manifest) is not dict or manifest.get('schema') != TRANSFER_MANIFEST_SCHEMA
            or set(manifest) != {'schema', 'artifacts'}
            or type(manifest['artifacts']) is not list):
        raise PermissionError('canonical transfer manifest required')
    rows = manifest['artifacts']
    if ([row.get('role') for row in rows if type(row) is dict]
            != list(REQUIRED_TRANSFER_ROLES)):
        raise PermissionError('complete ordered transfer roles required')
    names = [row.get('name') for row in rows if type(row) is dict]
    if len(names) != len(set(names)):
        raise PermissionError('transfer artifact names must be unique')
    verified = []
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for row in rows:
            if (set(row) != {'role', 'name', 'sha256', 'bytes'}
                    or type(row['name']) is not str
                    or PurePosixPath(row['name']).name != row['name']
                    or type(row['bytes']) is not int
                    or not 0 < row['bytes'] <= MAX_TRANSFER_ARTIFACT_BYTES
                    or type(row['sha256']) is not str or _HEX64.fullmatch(row['sha256']) is None):
                raise PermissionError('malformed transfer artifact identity')
            raw = _bounded_regular_bytes_at(
                root_fd, row['name'], MAX_TRANSFER_ARTIFACT_BYTES,
            )
            if len(raw) != row['bytes'] or hashlib.sha256(raw).hexdigest() != row['sha256']:
                raise PermissionError('transfer artifact identity mismatch')
            verified.append(row['name'])
        if set(os.listdir(root_fd)) != set(verified):
            raise PermissionError('unexpected transfer bundle member')
    finally:
        os.close(root_fd)
    return {'status': 'PASS', 'artifact_count': len(verified),
            'roles': list(REQUIRED_TRANSFER_ROLES), 'executed': False}


def _open_child_directory(parent_fd: int, name: str, *, create: bool) -> int:
    if create:
        try:
            os.mkdir(name, 0o755, dir_fd=parent_fd)
        except FileExistsError:
            pass
    fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                 dir_fd=parent_fd)
    info = os.fstat(fd)
    if not stat.S_ISDIR(info.st_mode):
        os.close(fd)
        raise PermissionError('release staging parent is not a directory')
    return fd


def _write_member(root_fd: int, path: str, data: bytes, mode: int) -> None:
    parts = PurePosixPath(path).parts
    directory_fd = os.dup(root_fd)
    opened = [directory_fd]
    try:
        for part in parts[:-1]:
            next_fd = _open_child_directory(directory_fd, part, create=True)
            opened.append(next_fd)
            directory_fd = next_fd
        fd = os.open(parts[-1], os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     mode, dir_fd=directory_fd)
        try:
            os.fchmod(fd, mode)
            view = memoryview(data)
            while view:
                written = os.write(fd, view)
                if written <= 0:
                    raise OSError('short release staging write')
                view = view[written:]
            os.fsync(fd)
        finally:
            os.close(fd)
        for value in reversed(opened):
            os.fsync(value)
    finally:
        for value in reversed(opened):
            os.close(value)


def stage_verified_release(*, archive_path: Path, evidence_path: Path,
                           destination: Path) -> dict[str, Any]:
    """Extract exact verified members into an existing empty directory.

    A failure leaves the partial staging directory intact for inspection.  It
    never deletes, overwrites, renames into place, or restores archive owners.
    """
    archive = _bounded_regular_bytes(Path(archive_path), MAX_ARCHIVE_BYTES)
    evidence_raw = _bounded_regular_bytes(Path(evidence_path), MAX_EVIDENCE_BYTES)
    try:
        evidence = json.loads(evidence_raw.decode('utf-8'), object_pairs_hook=_unique,
                              parse_constant=lambda value: (_ for _ in ()).throw(
                                  ValueError('nonfinite ' + value)))
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise PermissionError('invalid archive evidence JSON') from exc
    verify_release_archive_evidence(archive, evidence)
    destination = Path(destination)
    if not destination.is_absolute() or '..' in destination.parts:
        raise PermissionError('absolute staging destination required')
    info = destination.lstat()
    if not stat.S_ISDIR(info.st_mode) or destination.is_symlink():
        raise PermissionError('staging destination must be a real directory')
    root_fd = os.open(destination, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if os.listdir(root_fd):
            raise PermissionError('staging destination must be empty')
        rows = evidence['members']
        with tarfile.open(fileobj=BytesIO(archive), mode='r:') as handle:
            infos = handle.getmembers()
            for tar_info, row in zip(infos, rows, strict=True):
                extracted = handle.extractfile(tar_info)
                if extracted is None:
                    raise PermissionError('verified release member unavailable')
                data = extracted.read(MAX_MEMBER_BYTES + 1)
                _write_member(root_fd, row['path'], data, int(row['archive_mode'], 8))
        os.fsync(root_fd)
    finally:
        os.close(root_fd)
    observed = []
    for row in evidence['members']:
        path = destination.joinpath(*PurePosixPath(row['path']).parts)
        item = path.lstat()
        if (not stat.S_ISREG(item.st_mode) or item.st_nlink != 1
                or stat.S_IMODE(item.st_mode) != int(row['archive_mode'], 8)):
            raise PermissionError('staged release member metadata mismatch')
        raw = _bounded_regular_bytes(path, MAX_MEMBER_BYTES, allow_empty=True)
        if len(raw) != row['size'] or hashlib.sha256(raw).hexdigest() != row['sha256']:
            raise PermissionError('staged release member bytes mismatch')
        observed.append(row['path'])
    return {
        'schema': 'vixana.stage2.inert-release-staging-receipt/1',
        'status': 'STAGED_VERIFIED_NOT_INSTALLED',
        'archive_sha256': EXPECTED_ARCHIVE_SHA256,
        'members': observed,
        'member_count': len(observed),
        'service_started': False,
        'protected_path_accessed': False,
    }
