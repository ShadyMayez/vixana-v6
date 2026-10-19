"""Deterministic, inert packaging for the frozen Stage 2 deployment source."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import tarfile
from typing import Iterable


FROZEN_COMMIT = '1451210414604b9c47a9645818e24062f67c8c71'
FROZEN_TREE = '32bb7d2e797845541e3a35eb9f16e1c6352aff54'
ARCHIVE_FORMAT = 'USTAR_FIXED_V1'
EXPECTED_ARCHIVE_SHA256 = '754fbfdad45ec72a88168c8069a95837682ce3b0b01c5dfa47c20bc3ca358cc7'
APPROVED_PATHS = (
    'backend/__init__.py',
    'backend/automl/__init__.py',
    'backend/automl/v6/__init__.py',
    'backend/automl/v6/authorization.py',
    'backend/automl/v6/canonical.py',
    'backend/automl/v6/contracts.py',
    'backend/automl/v6/lineage.py',
    'backend/automl/v6/metric_registry.py',
    'backend/automl/v6/policies.py',
    'docs/engineering/recovery/STAGE2_PRIORITY_A_OPTION_A_CONFIG.json',
    'tools/release_engineering/__init__.py',
    'tools/release_engineering/stage2_broker_adapter.py',
    'tools/release_engineering/stage2_broker_plan.py',
    'tools/release_engineering/stage2_broker_service.py',
    'tools/release_engineering/stage2_collector_custody.py',
    'tools/release_engineering/stage2_deployment.py',
    'tools/release_engineering/stage2_deployment_manifest.py',
    'tools/release_engineering/stage2_external_signer.py',
    'tools/release_engineering/stage2_journal.py',
    'tools/release_engineering/stage2_protocol.py',
    'tools/release_engineering/stage2_resource_profile.py',
)
MAX_MEMBER_BYTES = 2 * 1024 * 1024


@dataclass(frozen=True)
class SourceMember:
    path: str
    git_mode: str
    archive_mode: int
    git_blob: str
    sha256: str
    data: bytes


def _git(repo: Path, *arguments: str) -> bytes:
    result = subprocess.run(
        ['git', *arguments], cwd=repo, check=False, capture_output=True,
        timeout=30)
    if result.returncode != 0:
        raise PermissionError('Git source identity command failed')
    return result.stdout


def _validate_path(value: str) -> None:
    path = PurePosixPath(value)
    if (not value or value.startswith('/') or '\\' in value
            or path.as_posix() != value or any(part in ('', '.', '..') for part in path.parts)
            or len(value.encode('utf-8')) > 100):
        raise PermissionError('unsafe or non-USTAR release path')


def source_members(repo: Path) -> tuple[SourceMember, ...]:
    """Read only exact regular blobs from the frozen Git tree."""
    repo = Path(repo).resolve()
    if tuple(sorted(APPROVED_PATHS)) != APPROVED_PATHS or len(set(APPROVED_PATHS)) != 21:
        raise PermissionError('release allowlist must be 21 unique sorted paths')
    for path in APPROVED_PATHS:
        _validate_path(path)
    tree = _git(repo, 'rev-parse', FROZEN_COMMIT + '^{tree}').decode().strip()
    if tree != FROZEN_TREE:
        raise PermissionError('frozen release tree mismatch')
    members = []
    for path in APPROVED_PATHS:
        line = _git(repo, 'ls-tree', FROZEN_COMMIT, '--', path).decode().rstrip('\n')
        if '\n' in line or '\t' not in line:
            raise PermissionError('missing or ambiguous release member')
        identity, observed_path = line.split('\t', 1)
        fields = identity.split(' ')
        if len(fields) != 3 or observed_path != path or fields[1] != 'blob':
            raise PermissionError('release member is not an exact Git blob')
        git_mode, _, blob = fields
        if git_mode not in ('100644', '100755'):
            raise PermissionError('symlink, submodule or unsupported mode refused')
        data = _git(repo, 'cat-file', 'blob', blob)
        if len(data) > MAX_MEMBER_BYTES:
            raise PermissionError('release member exceeds size bound')
        members.append(SourceMember(
            path=path, git_mode=git_mode,
            archive_mode=0o755 if git_mode == '100755' else 0o644,
            git_blob=blob, sha256=hashlib.sha256(data).hexdigest(), data=data))
    return tuple(members)


def _octal(value: int, width: int) -> bytes:
    encoded = format(value, 'o').encode('ascii')
    if len(encoded) > width - 1:
        raise OverflowError('USTAR numeric field overflow')
    return encoded.rjust(width - 1, b'0') + b'\0'


def _header(member: SourceMember) -> bytes:
    header = bytearray(512)
    name = member.path.encode('utf-8')
    header[0:len(name)] = name
    header[100:108] = _octal(member.archive_mode, 8)
    header[108:116] = _octal(0, 8)
    header[116:124] = _octal(0, 8)
    header[124:136] = _octal(len(member.data), 12)
    header[136:148] = _octal(0, 12)
    header[148:156] = b'        '
    header[156:157] = b'0'
    header[257:263] = b'ustar\0'
    header[263:265] = b'00'
    checksum = sum(header)
    header[148:156] = format(checksum, '06o').encode('ascii') + b'\0 '
    return bytes(header)


def archive_bytes(members: Iterable[SourceMember]) -> bytes:
    """Serialize exact members as canonical fixed-metadata USTAR bytes."""
    values = tuple(members)
    if tuple(member.path for member in values) != APPROVED_PATHS:
        raise PermissionError('archive member order or inventory mismatch')
    output = bytearray()
    for member in values:
        output.extend(_header(member))
        output.extend(member.data)
        output.extend(b'\0' * (-len(member.data) % 512))
    output.extend(b'\0' * 1024)
    return bytes(output)


def build_release_archive(repo: Path) -> tuple[bytes, dict[str, object]]:
    members = source_members(repo)
    archive = archive_bytes(members)
    digest = hashlib.sha256(archive).hexdigest()
    if digest != EXPECTED_ARCHIVE_SHA256:
        raise PermissionError('canonical release archive digest mismatch')
    evidence = {
        'schema': 'vixana.stage2.release-archive-evidence/1',
        'format': ARCHIVE_FORMAT,
        'commit': FROZEN_COMMIT,
        'tree': FROZEN_TREE,
        'member_count': len(members),
        'archive_size_bytes': len(archive),
        'archive_sha256': digest,
        'members': [
            {'path': member.path, 'git_mode': member.git_mode,
             'archive_mode': format(member.archive_mode, '04o'),
             'git_blob': member.git_blob, 'size': len(member.data),
             'sha256': member.sha256}
            for member in members
        ],
    }
    verify_release_archive(repo, archive)
    return archive, evidence


def verify_release_archive(repo: Path, archive: bytes) -> dict[str, object]:
    """Reject any byte or semantic deviation from canonical release USTAR."""
    if type(archive) is not bytes or len(archive) > 64 * 1024 * 1024:
        raise PermissionError('bounded archive bytes required')
    expected_members = source_members(repo)
    expected = archive_bytes(expected_members)
    if archive != expected:
        raise PermissionError('release archive is not canonical')
    with tarfile.open(fileobj=BytesIO(archive), mode='r:') as handle:
        observed = handle.getmembers()
        if len(observed) != len(expected_members):
            raise PermissionError('unexpected release archive member count')
        for info, expected_member in zip(observed, expected_members, strict=True):
            if (info.name != expected_member.path or not info.isfile()
                    or info.issym() or info.islnk() or info.linkname
                    or info.mode != expected_member.archive_mode
                    or info.uid != 0 or info.gid != 0 or info.mtime != 0
                    or info.uname or info.gname or info.pax_headers
                    or info.size != len(expected_member.data)):
                raise PermissionError('unsafe or noncanonical archive member')
            extracted = handle.extractfile(info)
            if extracted is None or extracted.read() != expected_member.data:
                raise PermissionError('archive member content mismatch')
    return {
        'status': 'PASS', 'format': ARCHIVE_FORMAT,
        'member_count': len(expected_members),
        'archive_sha256': hashlib.sha256(archive).hexdigest(),
    }


def verify_release_archive_evidence_identity(
        archive: bytes, evidence: dict[str, object], *,
        expected_archive_sha256: str, expected_source_commit: str,
        expected_source_tree: str,
        expected_paths: tuple[str, ...] = APPROVED_PATHS) -> dict[str, object]:
    """Verify canonical bytes against an externally selected release identity."""
    if type(archive) is not bytes or len(archive) > 64 * 1024 * 1024:
        raise PermissionError('bounded archive bytes required')
    if type(evidence) is not dict or evidence.get('schema') != (
            'vixana.stage2.release-archive-evidence/1'):
        raise PermissionError('release archive evidence required')
    artifact = evidence.get('artifact')
    recipe = evidence.get('recipe')
    rows = evidence.get('members')
    if (type(artifact) is not dict or type(recipe) is not dict
            or type(rows) is not list or len(rows) != len(expected_paths)
            or tuple(sorted(expected_paths)) != expected_paths
            or len(set(expected_paths)) != len(expected_paths)):
        raise PermissionError('complete release archive evidence required')
    if (artifact.get('sha256') != expected_archive_sha256
            or artifact.get('size_bytes') != len(archive)
            or artifact.get('member_count') != len(expected_paths)
            or hashlib.sha256(archive).hexdigest() != expected_archive_sha256
            or recipe.get('source_commit') != expected_source_commit
            or recipe.get('source_tree') != expected_source_tree):
        raise PermissionError('release archive evidence identity mismatch')
    observed_members = []
    with tarfile.open(fileobj=BytesIO(archive), mode='r:') as handle:
        infos = handle.getmembers()
        if len(infos) != len(expected_paths):
            raise PermissionError('unexpected release archive member count')
        for info, row in zip(infos, rows, strict=True):
            if type(row) is not dict:
                raise PermissionError('malformed release member evidence')
            expected_path = row.get('path')
            if type(expected_path) is not str:
                raise PermissionError('malformed release member path')
            _validate_path(expected_path)
            if (expected_path not in expected_paths or info.name != expected_path
                    or not info.isfile() or info.issym() or info.islnk()
                    or info.linkname or info.uid != 0 or info.gid != 0
                    or info.mtime != 0 or info.uname or info.gname
                    or info.pax_headers or format(info.mode, '04o') != row.get('archive_mode')
                    or info.size != row.get('size')):
                raise PermissionError('unsafe or noncanonical archive member')
            extracted = handle.extractfile(info)
            if extracted is None:
                raise PermissionError('release member bytes unavailable')
            data = extracted.read(MAX_MEMBER_BYTES + 1)
            if (len(data) > MAX_MEMBER_BYTES or len(data) != row.get('size')
                    or hashlib.sha256(data).hexdigest() != row.get('sha256')):
                raise PermissionError('release member evidence mismatch')
            git_mode = row.get('git_mode')
            git_blob = row.get('git_blob')
            if (git_mode not in ('100644', '100755')
                    or type(git_blob) is not str or len(git_blob) != 40
                    or any(character not in '0123456789abcdef' for character in git_blob)
                    or row.get('archive_mode') != ('0755' if git_mode == '100755' else '0644')):
                raise PermissionError('release member mode mismatch')
            observed_members.append(SourceMember(
                path=expected_path, git_mode=git_mode, archive_mode=info.mode,
                git_blob=git_blob, sha256=str(row.get('sha256')),
                data=data))
    if tuple(member.path for member in observed_members) != expected_paths:
        raise PermissionError('release archive inventory mismatch')
    if archive_bytes(observed_members) != archive:
        raise PermissionError('release archive canonical byte mismatch')
    return {
        'status': 'PASS', 'format': ARCHIVE_FORMAT,
        'member_count': len(expected_paths), 'archive_sha256': expected_archive_sha256,
    }


def verify_release_archive_evidence(
        archive: bytes, evidence: dict[str, object]) -> dict[str, object]:
    """Verify the historical Amendment-3 archive identity."""
    return verify_release_archive_evidence_identity(
        archive, evidence,
        expected_archive_sha256=EXPECTED_ARCHIVE_SHA256,
        expected_source_commit=FROZEN_COMMIT,
        expected_source_tree=FROZEN_TREE,
    )


def _write_exclusive(path: Path, content: bytes) -> None:
    path = Path(path)
    descriptor = path.open('xb')
    try:
        descriptor.write(content)
        descriptor.flush()
        os.fsync(descriptor.fileno())
    finally:
        descriptor.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--repo', type=Path)
    parser.add_argument('--evidence-file', type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--output', type=Path)
    group.add_argument('--verify', type=Path)
    group.add_argument('--evidence', action='store_true')
    arguments = parser.parse_args()
    if arguments.verify is not None:
        if (arguments.repo is None) == (arguments.evidence_file is None):
            parser.error('--verify requires exactly one of --repo or --evidence-file')
        archive = arguments.verify.read_bytes()
        if arguments.evidence_file is not None:
            evidence = json.loads(arguments.evidence_file.read_bytes())
            result = verify_release_archive_evidence(archive, evidence)
        else:
            result = verify_release_archive(arguments.repo, archive)
        print(json.dumps(result, sort_keys=True, separators=(',', ':')))
        return 0
    if arguments.repo is None or arguments.evidence_file is not None:
        parser.error('--output and --evidence require --repo only')
    archive, evidence = build_release_archive(arguments.repo)
    if arguments.output is not None:
        _write_exclusive(arguments.output, archive)
    print(json.dumps(evidence, sort_keys=True, separators=(',', ':')))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
