"""Fail-closed offline staging for the verified Stage 2 release bundle.

This module never provisions a VM, changes system configuration, starts a
service, or accesses a protected journal.  It turns already-authorized bytes
into an inert staging tree and constructs the two manifests required by the
inactive deployment preflight.
"""
from __future__ import annotations

from dataclasses import dataclass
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
    FROZEN_COMMIT, FROZEN_TREE, verify_release_archive_evidence_identity,
)


SOURCE_MANIFEST_SCHEMA = 'vixana.stage2.installed-source-manifest/1'
DEPENDENCY_MANIFEST_SCHEMA = 'vixana.stage2.installed-dependency-manifest/1'
TRANSFER_MANIFEST_SCHEMA = 'vixana.stage2.inactive-transfer-manifest/1'
TRANSFER_AUTHORIZATION_SCHEMA = 'vixana.stage2.transfer-authorization/1'
DEPENDENCY_EXPECTATION_SCHEMA = 'vixana.stage2.dependency-expectation/1'
TRANSFER_AUTHORIZATION_DECISION = 'AUTHORIZE_STAGE2_FINAL_RELEASE_TRANSFER_AMENDMENT_4'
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


@dataclass(frozen=True)
class TransferAuthorization:
    """Externally pinned authority; never derived from transfer-bundle bytes."""
    raw_sha256: str
    decision: str
    authorization_id: str
    release: dict[str, Any]
    artifacts: tuple[dict[str, Any], ...]


def _validate_artifact_rows(rows: Any) -> tuple[dict[str, Any], ...]:
    if type(rows) is not list or len(rows) != len(REQUIRED_TRANSFER_ROLES):
        raise PermissionError('complete transfer artifact authority required')
    if [row.get('role') for row in rows if type(row) is dict] != list(REQUIRED_TRANSFER_ROLES):
        raise PermissionError('complete ordered transfer roles required')
    names = []
    output = []
    for row in rows:
        if (type(row) is not dict
                or set(row) != {'role', 'name', 'sha256', 'bytes'}
                or type(row['name']) is not str
                or PurePosixPath(row['name']).name != row['name']
                or type(row['bytes']) is not int
                or not 0 < row['bytes'] <= MAX_TRANSFER_ARTIFACT_BYTES
                or type(row['sha256']) is not str
                or _HEX64.fullmatch(row['sha256']) is None):
            raise PermissionError('malformed transfer artifact identity')
        names.append(row['name'])
        output.append(dict(row))
    if len(names) != len(set(names)):
        raise PermissionError('transfer artifact names must be unique')
    return tuple(output)


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise PermissionError('duplicate release evidence field')
        result[key] = value
    return result


def _bounded_regular_bytes(path: Path, limit: int, *, allow_empty: bool = False) -> bytes:
    path = Path(path)
    try:
        parent_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError as exc:
        raise PermissionError('release input parent unavailable') from exc
    try:
        try:
            fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=parent_fd)
        except OSError as exc:
            raise PermissionError('release input unavailable') from exc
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
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=parent_fd)
    except OSError as exc:
        raise PermissionError('release input unavailable') from exc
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


def _canonical_json(raw: bytes, *, label: str) -> dict[str, Any]:
    try:
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique,
                           parse_constant=lambda item: (_ for _ in ()).throw(
                               ValueError('nonfinite ' + item)))
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise PermissionError('invalid ' + label + ' JSON') from exc
    if (type(value) is not dict or canonical_bytes(value) + b'\n' != raw):
        raise PermissionError(label + ' must use canonical newline-terminated JSON')
    return value


def load_transfer_authorization(*, authorization_path: Path,
                                trusted_raw_sha256: str,
                                trusted_decision: str) -> TransferAuthorization:
    """Load a packet selected by an external owner decision and raw digest."""
    if type(trusted_raw_sha256) is not str or _HEX64.fullmatch(trusted_raw_sha256) is None:
        raise PermissionError('trusted authorization digest required')
    raw = _bounded_regular_bytes(Path(authorization_path), MAX_EVIDENCE_BYTES)
    if hashlib.sha256(raw).hexdigest() != trusted_raw_sha256:
        raise PermissionError('transfer authorization trust-root mismatch')
    value = _canonical_json(raw, label='transfer authorization')
    if set(value) != {
            'schema', 'decision_requested', 'authorization_status', 'authorization_id',
            'release', 'artifacts', 'prohibitions', 'context'}:
        raise PermissionError('transfer authorization fields missing or unexpected')
    if (value['schema'] != TRANSFER_AUTHORIZATION_SCHEMA
            or value['decision_requested'] != TRANSFER_AUTHORIZATION_DECISION
            or value['authorization_status'] != 'OWNER_AUTHORIZATION_REQUIRED'
            or trusted_decision != value['decision_requested']):
        raise PermissionError('matching external owner decision required')
    if type(value['authorization_id']) is not str or not value['authorization_id']:
        raise PermissionError('transfer authorization identity required')
    context = value['context']
    if (type(context) is not dict or set(context) != {
            'historical_release', 'guest_release_difference',
            'host_tools_not_installed', 'stage3_excluded',
            'dependency_policy', 'operational_boundary'}):
        raise PermissionError('complete transfer authorization context required')
    release = value['release']
    if (type(release) is not dict or set(release) != {
            'source_commit', 'source_tree', 'archive_sha256',
            'archive_size_bytes', 'member_count'}
            or any(type(release[name]) is not str or _HEX64.fullmatch(release[name]) is None
                   for name in ('archive_sha256',))
            or any(type(release[name]) is not str or len(release[name]) != 40
                   or any(character not in '0123456789abcdef'
                          for character in release[name])
                   for name in ('source_commit', 'source_tree'))
            or type(release['archive_size_bytes']) is not int
            or not 0 < release['archive_size_bytes'] <= MAX_ARCHIVE_BYTES
            or release['member_count'] != len(APPROVED_PATHS)):
        raise PermissionError('malformed authorized release identity')
    prohibitions = value['prohibitions']
    if (type(prohibitions) is not dict or prohibitions != {
            'service_activation': True, 'protected_qualification': True,
            'worker_launch': True, 'physical_fit': True}):
        raise PermissionError('complete transfer authorization prohibitions required')
    artifacts = _validate_artifact_rows(value['artifacts'])
    return TransferAuthorization(
        raw_sha256=trusted_raw_sha256, decision=trusted_decision,
        authorization_id=value['authorization_id'],
        release=dict(release), artifacts=artifacts,
    )


def source_manifest_bytes(evidence: dict[str, Any], *,
                          release_identity: dict[str, Any] | None = None) -> bytes:
    """Construct the installed-source manifest from verified archive evidence."""
    artifact = evidence.get('artifact') if type(evidence) is dict else None
    members = evidence.get('members') if type(evidence) is dict else None
    recipe = evidence.get('recipe') if type(evidence) is dict else None
    expected = ({'source_commit': FROZEN_COMMIT, 'source_tree': FROZEN_TREE,
                 'archive_sha256': EXPECTED_ARCHIVE_SHA256,
                 'member_count': len(APPROVED_PATHS)}
                if release_identity is None else release_identity)
    if (type(expected) is not dict
            or type(artifact) is not dict or type(members) is not list
            or type(recipe) is not dict or len(members) != len(APPROVED_PATHS)
            or artifact.get('sha256') != expected.get('archive_sha256')
            or artifact.get('member_count') != expected.get('member_count')
            or recipe.get('source_commit') != expected.get('source_commit')
            or recipe.get('source_tree') != expected.get('source_tree')):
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


def dependency_expectation_manifest_bytes(*, apt_sources: dict[str, Any],
                                          direct_versions: list[str],
                                          wheel: dict[str, Any],
                                          requirements: dict[str, Any]) -> bytes:
    """Construct immutable pre-install dependency expectations.

    Installed interpreter and full apt-transaction hashes remain future observed
    measurements; this manifest never claims they are already installed.
    """
    if (type(apt_sources) is not dict or set(apt_sources) != {
            'allowed_suites', 'allowed_components', 'architectures',
            'archive_keyring', 'third_party_apt_sources_allowed'}
            or type(apt_sources['allowed_suites']) is not list
            or type(apt_sources['allowed_components']) is not list
            or apt_sources['architectures'] != ['amd64']
            or apt_sources['third_party_apt_sources_allowed'] is not False):
        raise PermissionError('exact signed apt source policy required')
    if (type(direct_versions) is not list or not direct_versions
            or any(type(item) is not str or '=' not in item for item in direct_versions)
            or len(set(direct_versions)) != len(direct_versions)):
        raise PermissionError('exact unique direct package versions required')
    if (type(wheel) is not dict or set(wheel) != {
            'name', 'version', 'filename', 'sha256'}
            or wheel['name'] != 'rfc8785'
            or type(wheel['version']) is not str
            or type(wheel['filename']) is not str
            or PurePosixPath(wheel['filename']).name != wheel['filename']
            or type(wheel['sha256']) is not str
            or _HEX64.fullmatch(wheel['sha256']) is None):
        raise PermissionError('exact rfc8785 wheel identity required')
    if (type(requirements) is not dict or set(requirements) != {
            'filename', 'sha256', 'exact_content'}
            or type(requirements['filename']) is not str
            or PurePosixPath(requirements['filename']).name != requirements['filename']
            or type(requirements['sha256']) is not str
            or _HEX64.fullmatch(requirements['sha256']) is None
            or type(requirements['exact_content']) is not str
            or hashlib.sha256(requirements['exact_content'].encode('utf-8')).hexdigest()
            != requirements['sha256']):
        raise PermissionError('exact requirements identity required')
    return canonical_bytes({
        'schema': DEPENDENCY_EXPECTATION_SCHEMA,
        'status': 'AUTHORIZED_INPUT_EXPECTATIONS_NOT_INSTALLED',
        'apt_sources': apt_sources,
        'direct_versions': direct_versions,
        'wheel': wheel,
        'requirements': requirements,
        'future_observed_measurements': [
            'complete_apt_transaction', 'installed_dpkg_versions',
            'deployed_python_sha256', 'installed_dependency_manifest_sha256',
        ],
    }) + b'\n'


def verify_dependency_expectation_bytes(raw: bytes) -> dict[str, Any]:
    value = _canonical_json(raw, label='dependency expectation')
    if (value.get('schema') != DEPENDENCY_EXPECTATION_SCHEMA
            or value.get('status') != 'AUTHORIZED_INPUT_EXPECTATIONS_NOT_INSTALLED'):
        raise PermissionError('dependency expectation schema or status mismatch')
    rebuilt = dependency_expectation_manifest_bytes(
        apt_sources=value.get('apt_sources'),
        direct_versions=value.get('direct_versions'),
        wheel=value.get('wheel'), requirements=value.get('requirements'))
    if rebuilt != raw:
        raise PermissionError('dependency expectation is not reproducible')
    return value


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


def verify_transfer_bundle(root: Path, manifest: dict[str, Any], *,
                           authority: TransferAuthorization) -> dict[str, Any]:
    """Verify seven bundle roles against externally pinned owner authority."""
    root = Path(root)
    if type(authority) is not TransferAuthorization:
        raise PermissionError('external transfer authority required')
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
    rows = _validate_artifact_rows(manifest['artifacts'])
    if rows != authority.artifacts:
        raise PermissionError('transfer manifest differs from external authority')
    verified = []
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for row in rows:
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
            'roles': list(REQUIRED_TRANSFER_ROLES),
            'authorization_id': authority.authorization_id,
            'authorization_sha256': authority.raw_sha256, 'executed': False}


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
                           destination: Path,
                           release_identity: dict[str, Any] | None = None) -> dict[str, Any]:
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
    expected = ({'source_commit': FROZEN_COMMIT, 'source_tree': FROZEN_TREE,
                 'archive_sha256': EXPECTED_ARCHIVE_SHA256,
                 'archive_size_bytes': len(archive),
                 'member_count': len(APPROVED_PATHS)}
                if release_identity is None else release_identity)
    if type(expected) is not dict:
        raise PermissionError('release identity required')
    verify_release_archive_evidence_identity(
        archive, evidence,
        expected_archive_sha256=expected.get('archive_sha256'),
        expected_source_commit=expected.get('source_commit'),
        expected_source_tree=expected.get('source_tree'),
    )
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
        'archive_sha256': expected['archive_sha256'],
        'members': observed,
        'member_count': len(observed),
        'service_started': False,
        'protected_path_accessed': False,
    }


def authorized_inactive_release_preflight(
        *, bundle_root: Path, transfer_manifest_path: Path,
        authorization_path: Path, trusted_authorization_sha256: str,
        trusted_authorization_decision: str,
        expected_source_manifest_sha256: str,
        expected_dependency_manifest_sha256: str,
        destination: Path) -> dict[str, Any]:
    """Actual safe deployment path: authorize, verify, then stage.

    The authorization and transfer manifest must both be outside the seven-file
    bundle.  No installation, owner change, service action, or protected access
    occurs here.
    """
    bundle_root = Path(bundle_root).absolute()
    authorization_path = Path(authorization_path).absolute()
    transfer_manifest_path = Path(transfer_manifest_path).absolute()
    if (authorization_path.is_relative_to(bundle_root)
            or transfer_manifest_path.is_relative_to(bundle_root)):
        raise PermissionError('authority and transfer manifest must be out-of-bundle')
    authority = load_transfer_authorization(
        authorization_path=authorization_path,
        trusted_raw_sha256=trusted_authorization_sha256,
        trusted_decision=trusted_authorization_decision)
    by_role = {row['role']: row for row in authority.artifacts}
    if (by_role['source_manifest']['sha256'] != expected_source_manifest_sha256
            or by_role['dependency_manifest']['sha256']
            != expected_dependency_manifest_sha256):
        raise PermissionError('deployment configuration differs from transfer authority')
    manifest_raw = _bounded_regular_bytes(transfer_manifest_path, MAX_EVIDENCE_BYTES)
    manifest = _canonical_json(manifest_raw, label='transfer manifest')
    bundle = verify_transfer_bundle(bundle_root, manifest, authority=authority)
    evidence_path = bundle_root / by_role['archive_evidence']['name']
    evidence_raw = _bounded_regular_bytes(evidence_path, MAX_EVIDENCE_BYTES)
    evidence = _canonical_json(evidence_raw, label='archive evidence')
    source_raw = _bounded_regular_bytes(
        bundle_root / by_role['source_manifest']['name'], MAX_EVIDENCE_BYTES)
    if source_manifest_bytes(evidence, release_identity=authority.release) != source_raw:
        raise PermissionError('source manifest differs from authorized release evidence')
    dependency_raw = _bounded_regular_bytes(
        bundle_root / by_role['dependency_manifest']['name'], MAX_EVIDENCE_BYTES)
    dependency = verify_dependency_expectation_bytes(dependency_raw)
    if (dependency['wheel']['filename'] != by_role['rfc8785_wheel']['name']
            or dependency['wheel']['sha256'] != by_role['rfc8785_wheel']['sha256']
            or dependency['requirements']['filename']
            != by_role['requirements_lock']['name']
            or dependency['requirements']['sha256']
            != by_role['requirements_lock']['sha256']):
        raise PermissionError('dependency manifest differs from authorized artifacts')
    staged = stage_verified_release(
        archive_path=bundle_root / by_role['release_archive']['name'],
        evidence_path=evidence_path, destination=destination,
        release_identity=authority.release)
    return {
        'schema': 'vixana.stage2.authorized-inactive-release-preflight/1',
        'status': 'AUTHORIZED_BUNDLE_VERIFIED_AND_STAGED_NOT_INSTALLED',
        'authorization_id': authority.authorization_id,
        'authorization_decision': authority.decision,
        'authorization_sha256': authority.raw_sha256,
        'bundle': bundle, 'staging': staged,
        'service_started': False, 'installation_performed': False,
        'protected_path_accessed': False,
    }
