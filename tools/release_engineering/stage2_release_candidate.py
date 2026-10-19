"""Reproducible builder for a proposed Stage 2 deployment release.

The selected commit and expected identity come from a release amendment.  This
tool does not approve that amendment, install files, or activate services.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import subprocess
from typing import Any

from .stage2_release_archive import (
    APPROVED_PATHS, ARCHIVE_FORMAT, MAX_MEMBER_BYTES, SourceMember,
    archive_bytes, verify_release_archive_evidence_identity,
)


def _git(repo: Path, *arguments: str) -> bytes:
    result = subprocess.run(
        ['git', *arguments], cwd=repo, check=False, capture_output=True,
        timeout=30)
    if result.returncode != 0:
        raise PermissionError('candidate Git identity command failed')
    return result.stdout


def candidate_members(repo: Path, source_commit: str) -> tuple[SourceMember, ...]:
    """Read exactly the deployed 21-path allowlist from one committed tree."""
    repo = Path(repo).resolve()
    commit = _git(repo, 'rev-parse', source_commit + '^{commit}').decode().strip()
    if commit != source_commit or len(commit) != 40:
        raise PermissionError('full exact candidate commit required')
    members = []
    for path in APPROVED_PATHS:
        line = _git(repo, 'ls-tree', source_commit, '--', path).decode().rstrip('\n')
        if '\n' in line or '\t' not in line:
            raise PermissionError('candidate member missing or ambiguous')
        identity, observed_path = line.split('\t', 1)
        mode, kind, blob = identity.split(' ')
        if (observed_path != path or kind != 'blob'
                or mode not in ('100644', '100755')):
            raise PermissionError('candidate member type or mode refused')
        data = _git(repo, 'cat-file', 'blob', blob)
        if len(data) > MAX_MEMBER_BYTES:
            raise PermissionError('candidate member exceeds size bound')
        members.append(SourceMember(
            path=path, git_mode=mode,
            archive_mode=0o755 if mode == '100755' else 0o644,
            git_blob=blob, sha256=hashlib.sha256(data).hexdigest(), data=data))
    return tuple(members)


def build_candidate(repo: Path, source_commit: str) -> tuple[bytes, dict[str, Any]]:
    """Build deterministic USTAR bytes and complete identity evidence."""
    repo = Path(repo).resolve()
    tree = _git(repo, 'rev-parse', source_commit + '^{tree}').decode().strip()
    members = candidate_members(repo, source_commit)
    archive = archive_bytes(members)
    digest = hashlib.sha256(archive).hexdigest()
    evidence = {
        'schema': 'vixana.stage2.release-archive-evidence/1',
        'status': 'PROPOSED_NOT_AUTHORIZED',
        'artifact': {
            'filename': 'vixana-stage2-release-' + source_commit[:7] + '.ustar',
            'sha256': digest, 'size_bytes': len(archive),
            'member_count': len(members),
        },
        'recipe': {
            'name': ARCHIVE_FORMAT,
            'implementation': 'tools/release_engineering/stage2_release_candidate.py',
            'source_commit': source_commit, 'source_tree': tree,
            'ordering': '21 unique approved paths in bytewise lexicographic order',
            'fixed_metadata': {
                'format': 'POSIX USTAR', 'uid': 0, 'gid': 0,
                'uname': '', 'gname': '', 'mtime': 0, 'typeflag': '0',
                'linkname': '', 'pax_headers': False,
            },
        },
        'members': [
            {'path': member.path, 'git_mode': member.git_mode,
             'archive_mode': format(member.archive_mode, '04o'),
             'git_blob': member.git_blob, 'size': len(member.data),
             'sha256': member.sha256}
            for member in members
        ],
        'boundaries': {
            'owner_authorized': False, 'service_activation_authorized': False,
            'protected_qualification_authorized': False,
        },
    }
    verify_release_archive_evidence_identity(
        archive, evidence, expected_archive_sha256=digest,
        expected_source_commit=source_commit, expected_source_tree=tree,
    )
    return archive, evidence


def verify_candidate(archive: bytes, evidence: dict[str, Any],
                     release_identity: dict[str, Any]) -> dict[str, object]:
    required = {'source_commit', 'source_tree', 'archive_sha256',
                'archive_size_bytes', 'member_count'}
    if type(release_identity) is not dict or set(release_identity) != required:
        raise PermissionError('exact candidate release identity required')
    if (release_identity['archive_size_bytes'] != len(archive)
            or release_identity['member_count'] != len(APPROVED_PATHS)):
        raise PermissionError('candidate release size or member count mismatch')
    return verify_release_archive_evidence_identity(
        archive, evidence,
        expected_archive_sha256=release_identity['archive_sha256'],
        expected_source_commit=release_identity['source_commit'],
        expected_source_tree=release_identity['source_tree'],
    )
