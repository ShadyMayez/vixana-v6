#!/usr/bin/env python3
"""Reconcile R30 catalog identities without executing recovered code."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import stat
import subprocess
import tarfile
import zipfile

FIELDS = ('ID', 'Milestone', 'Component', 'Original Path', 'Original SHA256',
          'Audit Status', 'Origin Hash Verified', 'Disposition', 'Reason',
          'Result Path', 'Git Blob', 'Git Commit')
COUNTS = {'EXACTLY_INTEGRATED': 1414, 'NOT_INTEGRATED': 807,
          'SUPERSEDED_BY_TRACKED': 339, 'UNTRACKED_IN_REPO': 45}
STATES = {'INTEGRATED_EXACT', 'INTEGRATED_ADAPTED', 'ALREADY_IN_GIT',
          'SUPERSEDED_VERIFIED', 'DUPLICATE_VERIFIED', 'NONREUSABLE_EVIDENCE',
          'BLOCKED_SCIENCE_APPROVAL', 'BLOCKED_SECURITY',
          'BLOCKED_DEPENDENCY', 'UNRESOLVED_WITH_EVIDENCE'}


def digest(stream):
    h = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b''):
        h.update(chunk)
    return h.hexdigest()


def regular_child(root, relative):
    """Return a regular child while refusing absolute paths and symlink ancestors."""
    child = Path(relative)
    if child.is_absolute() or not child.parts or any(part in ('.', '..') for part in child.parts):
        return None
    path = root.resolve()
    for part in child.parts:
        path /= part
        if path.is_symlink():
            return None
    if not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
        return None
    return path


def verify_origins(rows, evidence_root):
    """Rehash only selected code members from the catalog; never extract archives."""
    evidence_root = evidence_root.resolve()
    results, archives = {}, defaultdict(list)
    for row in rows:
        if row['Integrated Status'] not in ('NOT_INTEGRATED', 'UNTRACKED_IN_REPO',
                                            'SUPERSEDED_BY_TRACKED'):
            continue
        source = row['Original Path']
        if source.startswith('archive:') and '::' in source:
            relative, member = source[8:].split('::', 1)
            archives[relative].append((row['ID'], member, row['SHA256']))
        elif source.startswith('disk:'):
            path = regular_child(evidence_root, source[5:])
            if path is None:
                results[row['ID']] = False
                continue
            with path.open('rb') as stream:
                results[row['ID']] = digest(stream) == row['SHA256']
        else:
            results[row['ID']] = False
    for relative, wanted in archives.items():
        path = regular_child(evidence_root, relative)
        if path is None:
            results.update((identifier, False) for identifier, _, _ in wanted)
            continue
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as archive:
                members = defaultdict(list)
                for member in archive.infolist():
                    members[member.filename].append(member)
                for identifier, name, expected in wanted:
                    selected = members.get(name, ())
                    member_type = stat.S_IFMT(selected[0].external_attr >> 16) if selected else 0
                    if (len(selected) != 1 or selected[0].is_dir()
                            or member_type not in (0, stat.S_IFREG)):
                        results[identifier] = False
                        continue
                    with archive.open(selected[0]) as stream:
                        results[identifier] = digest(stream) == expected
        else:
            with tarfile.open(path, 'r:*') as archive:
                members = defaultdict(list)
                for member in archive.getmembers():
                    members[member.name].append(member)
                for identifier, name, expected in wanted:
                    selected = members.get(name, ())
                    if len(selected) != 1 or not selected[0].isfile():
                        results[identifier] = False
                        continue
                    with archive.extractfile(selected[0]) as stream:
                        results[identifier] = digest(stream) == expected
    return results


def tree_blobs(repo, ref):
    raw = subprocess.check_output(['git', '-C', str(repo), 'ls-tree', '-rz', ref])
    result = {}
    for entry in filter(None, raw.split(b'\0')):
        header, name = entry.split(b'\t', 1)
        _, kind, blob = header.split(b' ', 2)
        if kind == b'blob':
            result[name.decode('utf-8', 'surrogateescape')] = blob.decode()
    return result


def repo_file_matches(repo, relative, expected_sha256):
    path = regular_child(repo, relative)
    if path is None:
        return False
    with path.open('rb') as stream:
        return digest(stream) == expected_sha256


def build(catalog, evidence_root, repo, baseline_commit, decisions):
    with catalog.open(newline='', encoding='utf-8') as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != 2605 or len({row['ID'] for row in rows}) != 2605:
        raise ValueError('expected 2,605 unique catalog IDs')
    if Counter(row['Integrated Status'] for row in rows) != COUNTS:
        raise ValueError('catalog status totals changed')
    if set(decisions) - {row['ID'] for row in rows}:
        raise ValueError('unknown decision ID')
    current = tree_blobs(repo, 'HEAD')
    prior = tree_blobs(repo, baseline_commit)
    origins = verify_origins(rows, evidence_root)
    if len(origins) != 1191 or not all(origins.values()):
        raise ValueError('an external or untracked origin failed SHA-256 verification')
    output = []
    committed_results = {}
    for row in rows:
        identifier, audit = row['ID'], row['Integrated Status']
        result_path, blob, commit = '', '', ''
        if audit == 'EXACTLY_INTEGRATED':
            path = row['Intended Repo Path']
            if (path in prior and current.get(path) == prior[path]
                    and repo_file_matches(repo, path, row['SHA256'])):
                state, reason = 'ALREADY_IN_GIT', 'Current Git blob matches the catalog-era tracked blob and reported SHA-256.'
                result_path, blob = path, current[path]
            else:
                state, reason = 'UNRESOLVED_WITH_EVIDENCE', 'Reported tracked identity does not match current Git path/blob.'
        elif audit == 'SUPERSEDED_BY_TRACKED':
            state, reason = 'UNRESOLVED_WITH_EVIDENCE', 'Origin rehashed; same-filename heuristic and historical Git-object presence do not prove functional supersession.'
        elif audit == 'UNTRACKED_IN_REPO':
            state, reason = 'UNRESOLVED_WITH_EVIDENCE', 'Historical untracked byte variant; approval and current semantics need review.'
        else:
            state, reason = 'UNRESOLVED_WITH_EVIDENCE', 'Origin hash verified; acceptance, compatibility and reuse review pending.'
        if identifier in decisions:
            decision = decisions[identifier]
            state, reason = decision['disposition'], decision['reason']
            if state not in STATES or not reason:
                raise ValueError('invalid decision: ' + identifier)
            result_path, commit = decision.get('result_path', ''), decision.get('commit', '')
            if state.startswith('INTEGRATED_') or state == 'SUPERSEDED_VERIFIED':
                if not result_path or not commit or result_path not in current:
                    raise ValueError('integrated result is not tracked: ' + identifier)
                blob = current[result_path]
                if commit not in committed_results:
                    committed_results[commit] = tree_blobs(repo, commit)
                if committed_results[commit].get(result_path) != blob:
                    raise ValueError('integrated result commit/blob mismatch: ' + identifier)
                if state == 'INTEGRATED_EXACT' and not repo_file_matches(repo, result_path, row['SHA256']):
                    raise ValueError('exact result hash mismatch: ' + identifier)
        output.append(dict(zip(FIELDS, (identifier, row['Milestone'], row['Component'],
                          row['Original Path'], row['SHA256'], audit,
                          'yes' if identifier in origins else 'not_rechecked', state,
                          reason, result_path, blob, commit))))
    return output


def main():
    parser = argparse.ArgumentParser()
    for option in ('catalog', 'evidence-root', 'repo', 'decisions', 'output'):
        parser.add_argument('--' + option, required=True, type=Path)
    parser.add_argument('--baseline-commit', required=True)
    args = parser.parse_args()
    decisions = json.loads(args.decisions.read_text())
    rows = build(args.catalog, args.evidence_root, args.repo, args.baseline_commit, decisions)
    with args.output.open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, FIELDS, lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps({'records': len(rows),
                      'origin_hashes_verified': sum(row['Origin Hash Verified'] == 'yes' for row in rows),
                      'dispositions': dict(Counter(row['Disposition'] for row in rows))}, sort_keys=True))


if __name__ == '__main__':
    main()
