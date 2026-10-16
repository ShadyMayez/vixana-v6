"""Bounded synthetic parsing with an immutable account of every source byte."""
from dataclasses import dataclass
import json
import re
from .common import MAX_SOURCE_BYTES, MAX_ROWS, GovernanceError, canonical, digest, require
from .frozen import load_verifier
from .profile import current_profile

NUMERIC = frozenset({'numeric', 'real', 'integer', 'float'})
NOMINAL = frozenset({'nominal', 'categorical'})


def validate_arff_subset(raw):
    """Reject ambiguous declarations before the frozen parser is consulted.

    Dense numeric/nominal ARFF only; plain attribute names, balanced nominal
    tokens, percent comments, and no empty trailing data fields.
    """
    token = r"(?:[A-Za-z0-9_.+-]+|'[^'\\\r\n]*'|\"[^\"\\\r\n]*\")"
    nominal = r"\{\s*" + token + r"(?:\s*,\s*" + token + r")*\s*\}"
    attribute = re.compile(r"@attribute\s+[A-Za-z_][A-Za-z0-9_]*\s+(?:numeric|real|integer|" + nominal + r")", re.IGNORECASE)
    in_data = False
    for line in raw.decode('utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('%'):
            continue
        if not in_data:
            if line.lower() == '@data':
                in_data = True
            elif re.match(r'@attribute\s', line, re.IGNORECASE):
                require(attribute.fullmatch(line) is not None, 'AMBIGUOUS_ARFF_DECLARATION')
            else:
                require(re.fullmatch(r'@relation\s+' + token, line, re.IGNORECASE) is not None,
                        'AMBIGUOUS_ARFF_DECLARATION')
        else:
            require(not line.endswith(','), 'INCONSISTENT_FIELD_COUNT')


def validate_schema(schema):
    require(type(schema) is dict and set(schema) == {'columns'}, 'INVALID_SCHEMA')
    columns = schema['columns']
    require(type(columns) is list and current_profile().min_features + 1 <= len(columns) <= current_profile().features + 1, 'INVALID_SCHEMA')
    names = set()
    targets = 0
    for column in columns:
        require(type(column) is dict and {'name', 'type', 'role'} <= set(column), 'INVALID_SCHEMA')
        require(set(column) <= {'name', 'type', 'role', 'vocabulary'}, 'UNSUPPORTED_SCHEMA_ATTRIBUTE')
        name = column['name']
        require(type(name) is str and 0 < len(name) <= 80 and name == name.strip() and name not in names, 'SCHEMA_IDENTITY_COLLISION')
        names.add(name)
        require(type(column['role']) is str and column['role'] in {'feature', 'target'}, 'UNSUPPORTED_ATTRIBUTE_ROLE')
        targets += column['role'] == 'target'
        kind = column['type']
        require(type(kind) is str and kind in NUMERIC | NOMINAL, 'UNSUPPORTED_ATTRIBUTE_TYPE')
        if kind in NOMINAL:
            vocab = column.get('vocabulary')
            require(type(vocab) is list and 1 <= len(vocab) <= 50, 'MISSING_NOMINAL_VOCABULARY')
            require(all(type(v) is str and v and v == v.strip() for v in vocab), 'INVALID_NOMINAL_VOCABULARY')
            require(len({v.casefold() for v in vocab}) == len(vocab), 'CATEGORY_COLLISION')
        else:
            require('vocabulary' not in column, 'INVALID_SCHEMA')
    require(targets == 1, 'INVALID_TARGET_SCHEMA')
    return columns


@dataclass(frozen=True)
class ByteSpan:
    start: int
    end: int
    kind: str


@dataclass(frozen=True)
class PhysicalRecord:
    index: int
    start: int
    end: int
    values: tuple[str, ...]
    # Frozen verifier record spans include their terminating separator.
    verifier_end: int


@dataclass(frozen=True)
class ParsedSource:
    raw: bytes
    source_digest: str
    schema_json: bytes
    format: str
    records: tuple[PhysicalRecord, ...]
    spans: tuple[ByteSpan, ...]


def parse_synthetic(raw: bytes, schema: dict, format: str) -> ParsedSource:
    require(type(raw) is bytes and 0 < len(raw) <= current_profile().source_bytes, 'SOURCE_SIZE_LIMIT')
    require(type(format) is str and format in {'CSV', 'WEKA_ARFF'}, 'UNSUPPORTED_FORMAT')
    columns = validate_schema(schema)
    try:
        raw.decode('utf-8', errors='strict')
    except UnicodeError as exc:
        raise GovernanceError('INVALID_UTF8') from exc
    require(b'\x00' not in raw, 'UNSUPPORTED_CONTROL_BYTE')
    verifier = load_verifier()
    try:
        if format == 'CSV':
            header, names, parsed = verifier.strict_parse_rfc4180_csv(raw)
        else:
            validate_arff_subset(raw)
            header, _, attributes, parsed = verifier.strict_parse_weka_arff(raw)
            names = [a['name'] for a in attributes]
            require(len(set(names)) == len(names), 'AMBIGUOUS_ARFF_DECLARATION')
            declared = {c['name']: c for c in columns}
            for attribute in attributes:
                expected = declared.get(attribute['name'])
                require(expected is not None, 'SCHEMA_SUBSTITUTION')
                kind = attribute['type'].lower()
                require((kind in NUMERIC and expected['type'] in NUMERIC) or
                        (kind in NOMINAL and expected['type'] in NOMINAL), 'ARFF_ATTRIBUTE_TYPE_MISMATCH')
                if kind in NOMINAL:
                    require(attribute.get('vocabulary') == expected.get('vocabulary'), 'ARFF_VOCABULARY_MISMATCH')
        bound = verifier.bind_schema_to_physical_header(names, columns)
    except GovernanceError:
        raise
    except Exception as exc:
        raise GovernanceError('STRICT_PARSE_REJECTED', str(exc)) from exc
    require(current_profile().min_rows <= len(parsed) <= current_profile().rows, 'RECORD_COUNT_LIMIT')
    records = []
    occupied = []
    for index, (start, end, values) in enumerate(parsed):
        require(len(values) == len(bound), 'INCONSISTENT_FIELD_COUNT')
        content_end = end
        if raw[start:end].endswith(b'\r\n'):
            content_end -= 2
        elif raw[start:end].endswith((b'\n', b'\r')):
            content_end -= 1
        require(0 <= start < content_end <= end <= len(raw), 'MALFORMED_OFFSETS')
        records.append(PhysicalRecord(index, start, content_end, tuple(values), end))
        occupied.append(ByteSpan(start, content_end, 'record'))
    # Fill every gap explicitly, including header/metadata/comments/separators.
    spans = []
    cursor = 0
    for record_span in occupied + [ByteSpan(len(raw), len(raw), 'end')]:
        require(record_span.start >= cursor, 'OVERLAPPING_RECORD_SPANS')
        while cursor < record_span.start:
            next_newline = raw.find(b'\n', cursor, record_span.start)
            end = next_newline + 1 if next_newline >= 0 else record_span.start
            chunk = raw[cursor:end]
            stripped = chunk.strip()
            if not stripped:
                kind = 'separator' if end < len(raw) else 'trailing'
            elif stripped.startswith((b'%', b'#')):
                kind = 'comment'
            elif format == 'WEKA_ARFF':
                kind = 'metadata'
            else:
                kind = 'header'
            spans.append(ByteSpan(cursor, end, kind))
            cursor = end
        if record_span.kind != 'end':
            spans.append(record_span)
            cursor = record_span.end
    result = ParsedSource(raw, digest(raw), canonical({'columns': bound}), format, tuple(records), tuple(spans))
    validate_byte_account(result)
    return result


def validate_byte_account(parsed: ParsedSource):
    require(type(parsed) is ParsedSource, 'TYPED_PARSED_SOURCE_REQUIRED')
    require(type(parsed.raw) is bytes and 0 < len(parsed.raw) <= current_profile().source_bytes, 'SOURCE_SIZE_LIMIT')
    require(type(parsed.schema_json) is bytes and len(parsed.schema_json) <= MAX_SOURCE_BYTES, 'SCHEMA_SIZE_LIMIT')
    require(digest(parsed.raw) == parsed.source_digest, 'SOURCE_DIGEST_MISMATCH')
    require(type(parsed.records) is tuple and current_profile().min_rows <= len(parsed.records) <= current_profile().rows and
            all(type(r) is PhysicalRecord for r in parsed.records), 'MALFORMED_RECORDS')
    require(type(parsed.spans) is tuple and len(parsed.spans) <= current_profile().source_bytes and
            all(type(s) is ByteSpan for s in parsed.spans), 'MALFORMED_OFFSETS')
    cursor = 0
    for span in parsed.spans:
        require(type(span.start) is int and type(span.end) is int and span.start == cursor and
                span.start < span.end <= len(parsed.raw), 'UNACCOUNTED_SOURCE_BYTES')
        cursor = span.end
    require(cursor == len(parsed.raw), 'UNACCOUNTED_SOURCE_BYTES')
    record_spans = tuple((s.start, s.end) for s in parsed.spans if s.kind == 'record')
    require(record_spans == tuple((r.start, r.end) for r in parsed.records), 'MALFORMED_OFFSETS')
    require(tuple(r.index for r in parsed.records) == tuple(range(len(parsed.records))), 'RECORD_INDEX_MISMATCH')
    return b''.join(parsed.raw[s.start:s.end] for s in parsed.spans)


def verify_parsed(parsed):
    validate_byte_account(parsed)
    require(parsed == parse_synthetic(parsed.raw, json.loads(parsed.schema_json), parsed.format), 'PARSER_EVIDENCE_MISMATCH')
