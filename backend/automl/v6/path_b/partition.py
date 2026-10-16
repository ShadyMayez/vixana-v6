"""Synthetic Path B adapter; never calls legacy duplicate-to-development policy."""
import re
from .contracts import PROTOCOL, LABELS, require, digest


def salt_commitment(source, salt):
    require(type(salt) is str and re.fullmatch('[0-9a-f]{64}', salt), 'SALT')
    return digest(['path-b-salt/1', PROTOCOL, source, salt])


def partition(source, salt, precommit):
    require(source['protocol'] == PROTOCOL and source['scope'] == 'SYNTHETIC_ONLY', 'PROTOCOL')
    require(salt_commitment(source['source'], salt) == precommit, 'PRECOMMITMENT')
    rows = source['rows']
    require(len(rows) == 3810 and digest(rows) == source['rows_digest'], 'ROW_MANIFEST')
    require([r['ordinal'] for r in rows] == list(range(3810)), 'ORDINALS')
    require(len({r['feature'] for r in rows}) == 3810, 'DUPLICATE_FEATURES')
    groups = {s: [] for s in ('development', 'validation', 'final')}
    for label, n in [('Cammeo', 1630), ('Osmancik', 2180)]:
        selected = [r for r in rows if r['nominal'] == label]
        require(len(selected) == n and all(r['target'] == LABELS[label] for r in selected), 'CENSUS')
        selected.sort(key=lambda r: (digest(['path-b-split/1', PROTOCOL, source['source'], label, r['ordinal'], salt]), r['ordinal']))
        first, second = 7*n//10, 7*n//10+3*n//20
        for name, section in zip(groups, (selected[:first], selected[first:second], selected[second:])):
            groups[name].extend(section)
    manifests = {}
    for name, entries in groups.items():
        entries.sort(key=lambda r: r['ordinal'])
        payload = dict(protocol=PROTOCOL, scope='SYNTHETIC_ONLY', source=source['source'],
            schema=source['schema'], rows_digest=source['rows_digest'], mapping=source['mapping'],
            salt_commitment=precommit, split=name,
            class_counts={label: sum(r['nominal'] == label for r in entries) for label in LABELS}, entries=entries)
        manifests[name] = dict(payload=payload, digest=digest(payload))
    return manifests


def view(manifest, role):
    """Logical transport boundary only. OS custody remains a separate blocked gate."""
    p = manifest['payload']
    require(digest(p) == manifest['digest'] and p['protocol'] == PROTOCOL and p['scope'] == 'SYNTHETIC_ONLY', 'VIEW_BINDING')
    require((role, p['split']) in {('training', 'development'), ('evaluator', 'validation')}, 'VIEW_ACCESS_DENIED')
    body = {'x': [r['x'][:] for r in p['entries']], 'y': [r['target'] for r in p['entries']]}
    return dict(body, digest=digest(body), partition=manifest['digest'], role=role)
