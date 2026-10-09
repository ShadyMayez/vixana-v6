"""Isolated R4 ARFF header validator with fail-closed admission states.

No network, row parsing, source write, or historical-parser fallback occurs here.
All error offsets are zero-based offsets into the original input bytes.
The R3 lexical contract and nominal-tokenization adjudication are preserved.
R4 does not choose literal or split semantics for disputed nominal tokens.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import io
import unicodedata

from backend.automl.v6.canonical import CanonicalizationError, canonical_digest


_SPACE = b" \t"
VALIDATED_SCHEMA = "VALIDATED_SCHEMA"
INVALID_ARFF_SYNTAX = "INVALID_ARFF_SYNTAX"
UNRESOLVED_TOKENIZATION = "UNRESOLVED_TOKENIZATION"
UNRESOLVED_QUOTATION_SEMANTICS = "UNRESOLVED_QUOTATION_SEMANTICS"
UNSUPPORTED_GRAMMAR = "UNSUPPORTED_GRAMMAR"
SOURCE_ENCODING_ERROR = "SOURCE_ENCODING_ERROR"


@dataclass(frozen=True)
class HeaderError(ValueError):
    code: str
    byte_offset: int
    status: str = INVALID_ARFF_SYNTAX

    @property
    def admission_status(self) -> str:
        return self.status

    def __str__(self) -> str:
        return f"{self.status}:{self.code}@{self.byte_offset}"


@dataclass(frozen=True)
class Column:
    name: str
    type: str
    nominal_values: tuple[str, ...] | None
    occurrence: int

    def canonical(self) -> dict:
        return {"name": self.name, "type": self.type,
                "nominal_values": list(self.nominal_values) if self.nominal_values is not None else None,
                "occurrence": self.occurrence}


@dataclass(frozen=True)
class ValidatedARFFHeader:
    relation_name: str
    source_columns: tuple[Column, ...]
    header_end_offset: int
    header_sha256: str
    admission_status: str = VALIDATED_SCHEMA


def _decode_with_positions(data: bytes, positions: list[int]) -> str:
    try:
        return unicodedata.normalize("NFC", data.decode("utf-8", errors="strict"))
    except UnicodeDecodeError as exc:
        raise HeaderError("INVALID_UTF8", positions[exc.start],
                          SOURCE_ENCODING_ERROR) from exc


def _decode_raw(data: bytes, start: int) -> str:
    return _decode_with_positions(data, list(range(start, start + len(data))))


def _quoted(source: bytes, pos: int, base: int) -> tuple[str, int]:
    quote = source[pos]
    start = pos
    pos += 1
    value = bytearray()
    positions: list[int] = []
    while pos < len(source):
        char = source[pos]
        if char == quote:
            return _decode_with_positions(bytes(value), positions), pos + 1
        if char == ord("\\"):
            if pos + 1 >= len(source):
                raise HeaderError("UNTERMINATED_ESCAPE", base + pos)
            escaped = source[pos + 1]
            if escaped not in (quote, ord("\\")):
                raise HeaderError("UNSUPPORTED_ESCAPE", base + pos,
                                  UNRESOLVED_QUOTATION_SEMANTICS)
            value.append(escaped)
            positions.append(base + pos + 1)
            pos += 2
            continue
        value.append(char)
        positions.append(base + pos)
        pos += 1
    raise HeaderError("UNTERMINATED_QUOTED_VALUE", base + start)


def _comment_free(line: bytes, base: int) -> bytes:
    """Remove an ARFF comment only when its percent byte is outside quotes."""
    quote: int | None = None
    pos = 0
    while pos < len(line):
        char = line[pos]
        if quote is not None and char == ord("\\"):
            pos += 2
            continue
        if char in (ord("'"), ord('"')):
            if quote is None:
                quote = char
            elif char == quote:
                quote = None
        elif char == ord("%") and quote is None:
            return line[:pos]
        pos += 1
    return line


def _validate_name_token(source: bytes, start: int, end: int, base: int,
                         kind: str, *, quoted: bool) -> None:
    """Enforce the shared relation/attribute lexical boundary on original bytes.

    The name starts after declaration separators. A quote is syntactic; controls
    within quoted content remain unresolved and fail closed without a digest.
    """
    if quoted:
        for pos in range(start + 1, end - 1):
            if source[pos] < 0x20:
                raise HeaderError(f"AMBIGUOUS_{kind}_QUOTED_CONTROL",
                                  base + pos, UNRESOLVED_QUOTATION_SEMANTICS)
        return
    first = source[start]
    if first < 0x21 or first in b"{},%":
        raise HeaderError(f"INVALID_{kind}_NAME_INITIAL", base + start)
    for pos in range(start + 1, end):
        if source[pos] < 0x20:
            raise HeaderError(f"AMBIGUOUS_{kind}_NAME_CONTROL",
                              base + pos, UNSUPPORTED_GRAMMAR)


def _identifier(source: bytes, pos: int, base: int, kind: str) -> tuple[str, int]:
    while pos < len(source) and source[pos] in _SPACE:
        pos += 1
    if pos >= len(source):
        raise HeaderError(f"MISSING_{kind}_NAME", base + pos)
    start = pos
    if source[pos] in (ord("'"), ord('"')):
        value, pos = _quoted(source, pos, base)
        _validate_name_token(source, start, pos, base, kind, quoted=True)
        if not value:
            raise HeaderError(f"EMPTY_{kind}_NAME", base + start,
                              UNRESOLVED_QUOTATION_SEMANTICS)
        if value[0] in _SPACE.decode("ascii"):
            raise HeaderError(f"UNRESOLVED_{kind}_QUOTED_LEADING_SPACE",
                              base + start + 1, UNRESOLVED_QUOTATION_SEMANTICS)
        if pos < len(source) and source[pos] not in _SPACE:
            raise HeaderError(f"{kind}_NAME_DELIMITER_REQUIRED", base + pos)
        return value, pos
    _validate_name_token(source, start, start + 1, base, kind, quoted=False)
    while pos < len(source) and source[pos] not in _SPACE:
        if source[pos] in b"'\"{}%,\\":
            raise HeaderError(f"AMBIGUOUS_{kind}_NAME", base + pos,
                              UNSUPPORTED_GRAMMAR)
        pos += 1
    _validate_name_token(source, start, pos, base, kind, quoted=False)
    return _decode_raw(source[start:pos], base + start), pos


def _nominal(spec: bytes, base: int) -> tuple[str, ...]:
    values: list[str] = []
    pos = 1
    while True:
        while pos < len(spec) and spec[pos] in _SPACE:
            pos += 1
        start = pos
        if pos >= len(spec):
            raise HeaderError("UNMATCHED_NOMINAL_BRACE", base)
        if spec[pos] == ord("}"):
            raise HeaderError("EMPTY_NOMINAL_ENTRY", base + pos)
        if spec[pos] in (ord("'"), ord('"')):
            value, pos = _quoted(spec, pos, base)
            if not value:
                raise HeaderError("EMPTY_QUOTED_NOMINAL", base + start,
                                  UNRESOLVED_QUOTATION_SEMANTICS)
            while pos < len(spec) and spec[pos] in _SPACE:
                pos += 1
        else:
            while pos < len(spec) and spec[pos] not in b",}":
                # Only unquoted nominal context is disputed. A space or tab at
                # a token boundary can be formatting; low controls and embedded
                # whitespace cannot be interpreted as literal or split values.
                if spec[pos] < 0x20 and spec[pos] not in _SPACE:
                    raise HeaderError("UNRESOLVED_UNQUOTED_NOMINAL_CONTROL",
                                      base + pos, UNRESOLVED_TOKENIZATION)
                if spec[pos] in b"'\"{\\%":
                    raise HeaderError("AMBIGUOUS_UNQUOTED_NOMINAL", base + pos,
                                      UNSUPPORTED_GRAMMAR)
                pos += 1
            token = spec[start:pos].strip(_SPACE)
            if not token:
                raise HeaderError("EMPTY_NOMINAL_ENTRY", base + start)
            for i, char in enumerate(token):
                if char in _SPACE:
                    raise HeaderError("UNRESOLVED_UNQUOTED_NOMINAL_WHITESPACE",
                                      base + start + i, UNRESOLVED_TOKENIZATION)
            value = _decode_raw(token, base + start)
        if pos >= len(spec):
            raise HeaderError("UNMATCHED_NOMINAL_BRACE", base)
        if spec[pos] < 0x20 and spec[pos] not in _SPACE:
            raise HeaderError("UNRESOLVED_NOMINAL_DELIMITER_CONTROL",
                              base + pos, UNRESOLVED_TOKENIZATION)
        if spec[pos] == ord("}"):
            if spec[pos + 1:].strip(_SPACE):
                raise HeaderError("TRAILING_NOMINAL_BYTES", base + pos + 1)
            values.append(value)
            break
        if spec[pos] != ord(","):
            raise HeaderError("EXPECTED_NOMINAL_DELIMITER", base + pos)
        values.append(value)
        pos += 1
    if len(set(values)) != len(values):
        raise HeaderError("DUPLICATE_NOMINAL_VALUE", base, UNSUPPORTED_GRAMMAR)
    return tuple(sorted(values))


def _type(spec: bytes, base: int) -> tuple[str, tuple[str, ...] | None]:
    if spec.startswith(b"{"):
        return "nominal", _nominal(spec, base)
    low = spec.lower()
    if low in (b"numeric", b"real", b"integer"):
        return "numeric", None
    if low == b"string":
        return "string", None
    if low == b"date":
        return "date", None
    if low.startswith(b"date ") or low.startswith(b"date\t"):
        pos = 4
        while pos < len(spec) and spec[pos] in _SPACE:
            pos += 1
        if pos >= len(spec):
            return "date", None
        if spec[pos] not in (ord("'"), ord('"')):
            raise HeaderError("UNSUPPORTED_DATE_FORMAT_SYNTAX", base + pos,
                              UNSUPPORTED_GRAMMAR)
        value, end = _quoted(spec, pos, base)
        if not value or spec[end:].strip(_SPACE):
            raise HeaderError("INVALID_DATE_FORMAT_DECLARATION", base + end)
        return "date", None
    raise HeaderError("UNSUPPORTED_ATTRIBUTE_TYPE", base, UNSUPPORTED_GRAMMAR)


def validate_arff_header(raw: bytes) -> ValidatedARFFHeader:
    """Stage A: validate the complete header without hashing a schema."""
    relation: str | None = None
    columns: list[Column] = []
    name_counts: dict[str, int] = {}
    offset = 0
    for physical_line in io.BytesIO(raw):
        line = physical_line.rstrip(b"\r\n")
        # Validate even comments and unused relation text before a digest can exist.
        _decode_raw(line, offset)
        content = _comment_free(line, offset)
        leading = len(content) - len(content.lstrip(_SPACE))
        content = content[leading:].rstrip(_SPACE)
        base = offset + leading
        if not content:
            offset += len(physical_line)
            continue
        lower = content.lower()
        if lower.startswith(b"@relation"):
            if len(content) == 9 or content[9] not in _SPACE:
                raise HeaderError("RELATION_DIRECTIVE_DELIMITER", base + 9)
            if relation is not None:
                raise HeaderError("DUPLICATE_OR_LATE_RELATION", base)
            if columns:
                raise HeaderError("RELATION_AFTER_ATTRIBUTE", base)
            relation, end = _identifier(content, 9, base, "RELATION")
            if content[end:].strip(_SPACE):
                raise HeaderError("TRAILING_RELATION_BYTES", base + end)
        elif lower.startswith(b"@attribute"):
            if relation is None:
                raise HeaderError("MISSING_RELATION_BEFORE_ATTRIBUTE", base)
            if len(content) == 10 or content[10] not in _SPACE:
                raise HeaderError("ATTRIBUTE_DIRECTIVE_DELIMITER", base + 10)
            name, pos = _identifier(content, 10, base, "ATTRIBUTE")
            while pos < len(content) and content[pos] in _SPACE:
                pos += 1
            if pos >= len(content):
                raise HeaderError("MISSING_ATTRIBUTE_TYPE", base + pos)
            kind, values = _type(content[pos:], base + pos)
            occurrence = name_counts.get(name, 0)
            name_counts[name] = occurrence + 1
            columns.append(Column(name, kind, values, occurrence))
        elif lower.startswith(b"@data"):
            if lower != b"@data":
                raise HeaderError("DATA_DIRECTIVE_SYNTAX", base)
            if relation is None:
                raise HeaderError("MISSING_RELATION_BEFORE_DATA", base)
            if not columns:
                raise HeaderError("NO_ATTRIBUTES", base)
            end = offset + len(physical_line)
            return ValidatedARFFHeader(relation, tuple(columns), end,
                                       hashlib.sha256(raw[:end]).hexdigest())
        else:
            raise HeaderError("UNKNOWN_HEADER_DIRECTIVE", base,
                              UNSUPPORTED_GRAMMAR)
        offset += len(physical_line)
    raise HeaderError("MISSING_DATA_DIRECTIVE", offset)


def parse_arff_header(raw: bytes) -> dict:
    """Stage B: issue a canonical digest only after Stage A returns validated."""
    validated = validate_arff_header(raw)
    source_columns = [column.canonical() for column in validated.source_columns]
    canonical_columns = sorted(source_columns,
                               key=lambda column: (column["name"].encode("utf-8"), column["occurrence"]))
    try:
        schema_digest = canonical_digest(canonical_columns)
    except CanonicalizationError as exc:
        raise HeaderError("CANONICAL_SERIALIZATION_FAILED",
                          validated.header_end_offset, UNSUPPORTED_GRAMMAR) from exc
    return {"admission_status": VALIDATED_SCHEMA,
            "validation_status": "VALIDATED_ARFF_SCHEMA",
            "relation_name": validated.relation_name,
            "source_columns": source_columns,
            "columns": canonical_columns,
            "canonical_schema_sha256": schema_digest,
            "header_sha256": validated.header_sha256,
            "header_end_offset": validated.header_end_offset}


def assess_arff_header(raw: bytes) -> dict:
    """Expose every admission state without publishing a digest on failure."""
    try:
        return parse_arff_header(raw)
    except HeaderError as exc:
        return {"admission_status": exc.admission_status,
                "error_code": exc.code,
                "byte_offset": exc.byte_offset,
                "canonical_schema_sha256": None}
