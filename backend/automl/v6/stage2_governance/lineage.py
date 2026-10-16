"""Frozen canonical semantics, physical identities, target identities, and chains."""
from dataclasses import dataclass
import json
import math
import struct
from .common import CANONICAL_VERSION, GovernanceError, canonical, digest, require
from .parser import NUMERIC, NOMINAL, ParsedSource, verify_parsed, validate_schema
from .frozen import load_verifier
from .profile import _lineage_cache


def validate_bijection(mapping, source, target):
    require(type(mapping) is dict and all(type(k) is str and type(v) is str for k, v in mapping.items()), 'NON_BIJECTIVE_MAPPING')
    require(set(mapping) == set(source) and
            len(set(mapping.values())) == len(mapping) and set(mapping.values()) == set(target), 'NON_BIJECTIVE_MAPPING')


def canonical_features(values, schema, column_mapping=None, category_mapping=None, target_schema=None):
    return _canonical_features(values, schema, column_mapping, category_mapping, target_schema, load_verifier())


def _canonical_features(values, schema, column_mapping, category_mapping, target_schema, verifier):
    columns = validate_schema(schema)
    require(type(values) in (tuple, list) and len(values) == len(columns), 'INCONSISTENT_FIELD_COUNT')
    column_mapping = {} if column_mapping is None else column_mapping
    category_mapping = {} if category_mapping is None else category_mapping
    require(type(column_mapping) is dict and type(category_mapping) is dict, 'MALFORMED_MAPPING')
    names = [c['name'] for c in columns if c['role'] == 'feature']
    require(set(column_mapping) <= set(names), 'SCHEMA_SUBSTITUTION')
    mapped = [column_mapping.get(n, n) for n in names]
    require(all(type(n) is str and n for n in mapped) and len(set(mapped)) == len(names), 'NON_BIJECTIVE_MAPPING')
    require(set(category_mapping) <= {c['name'] for c in columns if c['role'] == 'feature' and c['type'] in NOMINAL}, 'CATEGORY_MAPPING_UNKNOWN_COLUMN')
    if column_mapping or category_mapping:
        require(target_schema is not None, 'MISSING_MAPPING_TARGET_SCHEMA')
        target_columns = validate_schema(target_schema)
        target_features = {c['name']: c for c in target_columns if c['role'] == 'feature'}
        require(set(mapped) == set(target_features), 'NON_BIJECTIVE_MAPPING')
        for column in columns:
            if column['role'] != 'feature':
                continue
            target_column = target_features[column_mapping.get(column['name'], column['name'])]
            require((column['type'] in NUMERIC and target_column['type'] in NUMERIC) or
                    (column['type'] in NOMINAL and target_column['type'] in NOMINAL), 'ATTRIBUTE_TYPE_MISMATCH')
            if column['type'] in NOMINAL:
                mapping = category_mapping.get(column['name'], {v:v for v in column['vocabulary']})
                validate_bijection(mapping, column['vocabulary'], target_column['vocabulary'])
    target = None
    for value, column in zip(values, columns):
        require(type(value) is str, 'UNSUPPORTED_FIELD_TYPE')
        if column['type'] in NUMERIC:
            try:
                number = float(value)
                require(math.isfinite(number), 'UNSUPPORTED_NUMERIC_VALUE')
                if column['type'] == 'integer':
                    require(number.is_integer(), 'ATTRIBUTE_TYPE_MISMATCH')
            except ValueError as exc:
                if isinstance(exc, GovernanceError):
                    raise
                raise GovernanceError('UNSUPPORTED_NUMERIC_VALUE') from exc
        else:
            mapping = category_mapping.get(column['name'])
            if mapping is not None:
                validate_bijection(mapping, column['vocabulary'], list(mapping.values()))
        try:
            normalized = verifier.normalize_field_value(value, column)
        except Exception as exc:
            raise GovernanceError('CANONICAL_NORMALIZATION_REJECTED', str(exc)) from exc
        require(normalized is not None, 'UNSUPPORTED_MISSING_VALUE')
        if column['role'] == 'target':
            target = normalized
    try:
        feature_digest, obj = verifier.extract_canonical_features(values, columns, column_mapping, category_mapping)
        return feature_digest, canonical(obj), canonical(target)
    except Exception as exc:
        raise GovernanceError('CANONICAL_NORMALIZATION_REJECTED', str(exc)) from exc


@dataclass(frozen=True)
class RowIdentity:
    index: int
    physical_digest: str
    raw_digest: str
    feature_digest: str
    feature_json: bytes
    target_json: bytes
    target_digest: str
    chain_head: str


@dataclass(frozen=True)
class LineageLedger:
    source_digest: str
    schema_digest: str
    canonicalization_version: str
    rows: tuple[RowIdentity, ...]
    physical_duplicates: tuple[tuple[int, ...], ...]
    logical_duplicates: tuple[tuple[int, ...], ...]
    chain_head: str


def build_lineage(parsed: ParsedSource):
    verify_parsed(parsed)
    # Cache only a content-hashed immutable ParsedSource inside one explicit
    # qualification context. Mutated records/bytes/schema produce a new key.
    cache = _lineage_cache.get()
    if cache is not None and parsed in cache:
        return cache[parsed]
    schema = json.loads(parsed.schema_json)
    rows = []
    physical = {}
    logical = {}
    labels = {}
    head = bytes(32)
    verifier = load_verifier()
    for record in parsed.records:
        raw = parsed.raw[record.start:record.end]
        physical_digest = digest(struct.pack('>QQ', record.start, record.end) + raw)
        raw_digest = digest(raw)
        feature_digest, feature_json, target = _canonical_features(record.values, schema, None, None, None, verifier)
        if feature_digest in labels:
            require(labels[feature_digest] == target, 'CONTRADICTORY_OBSERVATION_REJECTED')
        labels[feature_digest] = target
        physical.setdefault(raw_digest, []).append(record.index)
        logical.setdefault(feature_digest, []).append(record.index)
        head = bytes.fromhex(digest(head + bytes.fromhex(physical_digest) + bytes.fromhex(feature_digest)))
        rows.append(RowIdentity(record.index, physical_digest, raw_digest, feature_digest,
                                feature_json, target, digest(target), head.hex()))
    result = LineageLedger(parsed.source_digest, digest(parsed.schema_json), CANONICAL_VERSION, tuple(rows),
                         tuple(tuple(v) for v in physical.values() if len(v) > 1),
                         tuple(tuple(v) for v in logical.values() if len(v) > 1), head.hex())
    if cache is not None:
        cache.clear()  # At most one source/ledger retained; freed on context exit.
        cache[parsed] = result
    return result


def verify_lineage(parsed, ledger):
    require(type(ledger) is LineageLedger and ledger == build_lineage(parsed), 'LINEAGE_COMMITMENT_MISMATCH')
