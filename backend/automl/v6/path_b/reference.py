"""Independent byte scanner, numeric canonicalizer and source/partition replay.

Does not import producer parser, lineage or partition builder. Shared RFC8785 is
serialization, not shared parsing/assignment logic. Deliberately narrow dense ARFF
subset: exact seven ordered numeric attributes and nominal Class; reject ambiguity.
"""
import hashlib
import math
import re
import struct
import rfc8785
from .contracts import FEATURES, LABELS, PROTOCOL, require


def h(value):
    return hashlib.sha256(rfc8785.dumps(value)).hexdigest()

def raw_h(value):
    return hashlib.sha256(value).hexdigest()

def replay_source(raw, claimed):
    require(type(raw) is bytes and 0 < len(raw) <= 512*1024, 'SOURCE_SIZE')
    require(raw_h(raw) == claimed['source'], 'SOURCE_HASH')
    require(claimed['protocol'] == PROTOCOL and claimed['scope'] == 'SYNTHETIC_ONLY', 'SOURCE_SCOPE')
    schema = {'columns': [{'name': n, 'type': 'numeric', 'role': 'feature'} for n in FEATURES] +
              [{'name': 'Class', 'type': 'nominal', 'role': 'target', 'vocabulary': ['Cammeo', 'Osmancik']}]}
    require(claimed['schema'] == h(schema), 'SCHEMA_HASH')
    require(claimed['mapping'] == h(dict(protocol=PROTOCOL, mapping_id='path-b-target/1', nominal_to_integer=LABELS)), 'MAPPING_HASH')
    raw.decode('utf-8', errors='strict')
    rows, occupied, names, seen = [], [], [], {}
    relation = False
    data = False
    cursor = 0
    chain = bytes(32)
    while cursor < len(raw):
        start = cursor
        # Explicit LF/CRLF scanner, no producer line or ARFF helper.
        stop = raw.find(b'\n', start)
        finish = len(raw) if stop < 0 else stop + 1
        end = finish - (1 if stop >= 0 else 0)
        if end > start and raw[end-1:end] == b'\r':
            end -= 1
        text = raw[start:end].decode('utf-8').strip()
        require(not any(ord(c) < 32 and c != '\t' for c in text), 'CONTROL_BYTE')
        cursor = finish
        if not text or text.startswith('%'):
            continue
        if not data:
            if text.lower().startswith('@relation '):
                require(not relation and not names and re.fullmatch(r'@relation\s+[A-Za-z0-9_.-]+', text, re.I), 'RELATION')
                relation = True
            elif text.lower().startswith('@attribute '):
                match = re.fullmatch(r'@attribute\s+(\w+)\s+(.+)', text, re.I)
                require(relation and match is not None, 'ATTRIBUTE')
                name, kind = match.groups()
                index = len(names)
                require(index < 8 and name == (FEATURES + ['Class'])[index], 'SCHEMA_SUBSTITUTION')
                require((index < 7 and kind.lower() in ('numeric', 'real', 'integer')) or
                        (index == 7 and re.sub(r'\s', '', kind) == '{Cammeo,Osmancik}'), 'SCHEMA_TYPE')
                names.append(name)
            else:
                require(text.lower() == '@data' and len(names) == 8 and relation, 'HEADER')
                data = True
            continue
        fields = [v.strip() for v in text.split(',')]
        require(len(fields) == 8 and fields[-1] in LABELS, 'RECORD_SCHEMA')
        values = []
        for token in fields[:-1]:
            require(re.fullmatch(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?', token), 'NUMERIC_OR_MISSING')
            value = float(token)
            require(math.isfinite(value), 'NONFINITE')
            values.append(value)
        normalized = [int(v) if v.is_integer() else v for v in values]
        feature = h({'features': dict(zip(FEATURES, normalized))})
        nominal = fields[-1]
        if feature in seen:
            require(seen[feature] == nominal, 'CONTRADICTORY_LABEL')
            require(False, 'DUPLICATE_FEATURES')
        seen[feature] = nominal
        physical = raw_h(struct.pack('>QQ', start, end) + raw[start:end])
        chain = hashlib.sha256(chain + bytes.fromhex(physical) + bytes.fromhex(feature)).digest()
        rows.append(dict(ordinal=len(rows), start=start, end=end, verifier_end=finish,
            physical=physical, raw=raw_h(raw[start:end]), feature=feature, nominal=nominal,
            target=LABELS[nominal], target_digest=h(nominal), chain=chain.hex(), x=values))
        occupied.append((start, end))
    require(data and 500 <= len(rows) <= 10000, 'ROW_COUNT')
    # Account for every byte, including separators and trailing comments.
    spans, cursor = [], 0
    for start, end in occupied + [(len(raw), len(raw))]:
        while cursor < start:
            newline = raw.find(b'\n', cursor, start)
            finish = newline+1 if newline >= 0 else start
            chunk = raw[cursor:finish].strip()
            kind = ('separator' if finish < len(raw) else 'trailing') if not chunk else ('comment' if chunk.startswith(b'%') else 'metadata')
            spans.append([cursor, finish, kind])
            cursor = finish
        if start != end:
            spans.append([start, end, 'record'])
            cursor = end
    require(rows == claimed['rows'] and h(rows) == claimed['rows_digest'] and
            chain.hex() == claimed['chain'] and spans == claimed['spans'], 'FULL_MANIFEST_MISMATCH')
    require(sum(b-a for a,b,_ in spans) == len(raw), 'BYTE_ACCOUNTING')
    return rows


def replay_partition(source, salt, commitment, manifests):
    require(re.fullmatch('[0-9a-f]{64}', salt) is not None, 'SALT')
    require(commitment == h(['path-b-salt/1', PROTOCOL, source['source'], salt]), 'COMMITMENT')
    require(source['protocol'] == PROTOCOL and source['scope'] == 'SYNTHETIC_ONLY', 'PROTOCOL')
    require(len(source['rows']) == 3810 and source['rows_digest'] == h(source['rows']), 'SOURCE_MANIFEST')
    require(len({r['feature'] for r in source['rows']}) == 3810, 'DUPLICATE_FEATURES')
    require([r['ordinal'] for r in source['rows']] == list(range(3810)), 'ORDINALS')
    assigned = {}
    for label, count in [('Cammeo', 1630), ('Osmancik', 2180)]:
        members = [r for r in source['rows'] if r['nominal'] == label]
        require(len(members) == count and all(r['target'] == LABELS[label] for r in members), 'CENSUS')
        keys = [(h(['path-b-split/1', PROTOCOL, source['source'], label, r['ordinal'], salt]), r['ordinal']) for r in members]
        for rank, (_, ordinal) in enumerate(sorted(keys)):
            assigned[ordinal] = 'development' if rank < count*7//10 else ('validation' if rank < count*7//10+count*3//20 else 'final')
    require(set(manifests) == {'development', 'validation', 'final'}, 'PARTITIONS')
    for split, envelope in manifests.items():
        payload = envelope['payload']
        expected = [r for r in source['rows'] if assigned[r['ordinal']] == split]
        require(payload == dict(protocol=PROTOCOL, scope='SYNTHETIC_ONLY', source=source['source'],
            schema=source['schema'], rows_digest=source['rows_digest'], mapping=source['mapping'],
            salt_commitment=commitment, split=split,
            class_counts={label: sum(r['nominal'] == label for r in expected) for label in LABELS},
            entries=expected), 'PARTITION_MEMBERSHIP')
        require(envelope['digest'] == h(payload), 'PARTITION_HASH')
    return True
