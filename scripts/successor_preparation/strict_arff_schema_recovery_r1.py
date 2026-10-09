"""Isolated, fail-closed ARFF header recovery. No network or artifact writes.

This parser does not replace the historical recovery pipeline. It accepts only
the ARFF header forms whose byte-level interpretation is explicit here; unknown
dialect features raise a structured ambiguity instead of creating a schema.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import io
import unicodedata

from backend.automl.v6.canonical import canonical_digest


@dataclass(frozen=True)
class HeaderError(ValueError):
    code: str
    byte_offset: int
    status: str = "INVALID"

    def __str__(self) -> str:
        return f"{self.status}:{self.code}@{self.byte_offset}"


_SPACE = b" \t"


def _decode(token: bytes, offset: int) -> str:
    try:
        return unicodedata.normalize("NFC", token.decode("utf-8", errors="strict"))
    except UnicodeDecodeError as exc:
        raise HeaderError("INVALID_UTF8", offset + exc.start) from exc


def _name(line: bytes, pos: int, base: int) -> tuple[str, int]:
    while pos < len(line) and line[pos] in _SPACE:
        pos += 1
    if pos == len(line):
        raise HeaderError("MISSING_ATTRIBUTE_NAME", base + pos)
    start = pos
    if line[pos] in (ord("'"), ord('"')):
        value, pos = _quoted(line, pos, base)
        if pos < len(line) and line[pos] not in _SPACE:
            raise HeaderError("NAME_DELIMITER_REQUIRED", base + pos)
        return value, pos
    while pos < len(line) and line[pos] not in _SPACE:
        if line[pos] in b"'\"{}%,\\":
            raise HeaderError("AMBIGUOUS_ATTRIBUTE_NAME", base + pos, "AMBIGUOUS")
        pos += 1
    return _decode(line[start:pos], base + start), pos


def _quoted(line: bytes, pos: int, base: int) -> tuple[str, int]:
    opener = line[pos]
    start = pos
    pos += 1
    value = bytearray()
    while pos < len(line):
        char = line[pos]
        if char == opener:
            return _decode(bytes(value), base + start + 1), pos + 1
        if char == ord("\\"):
            if pos + 1 >= len(line):
                raise HeaderError("UNTERMINATED_ESCAPE", base + pos)
            escaped = line[pos + 1]
            if escaped not in (opener, ord("\\")):
                raise HeaderError("UNSUPPORTED_ESCAPE", base + pos, "AMBIGUOUS")
            value.append(escaped)
            pos += 2
            continue
        value.append(char)
        pos += 1
    raise HeaderError("UNTERMINATED_QUOTED_VALUE", base + start)


def _nominal(spec: bytes, base: int) -> list[str]:
    if not spec.startswith(b"{"):
        raise HeaderError("MISSING_NOMINAL_OPEN_BRACE", base)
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
                raise HeaderError("EMPTY_NOMINAL_ENTRY", base + start)
            while pos < len(spec) and spec[pos] in _SPACE:
                pos += 1
        else:
            while pos < len(spec) and spec[pos] not in b",}":
                if spec[pos] in b"'\"{\\%":
                    raise HeaderError("AMBIGUOUS_UNQUOTED_NOMINAL", base + pos, "AMBIGUOUS")
                pos += 1
            unquoted = spec[start:pos].strip(_SPACE)
            for relative, char in enumerate(unquoted):
                if char in _SPACE:
                    raise HeaderError("UNQUOTED_NOMINAL_WHITESPACE", base + start + relative)
            value = _decode(unquoted, base + start)
            if not value:
                raise HeaderError("EMPTY_NOMINAL_ENTRY", base + start)
        if pos >= len(spec):
            raise HeaderError("UNMATCHED_NOMINAL_BRACE", base)
        if spec[pos] == ord("}"):
            if spec[pos + 1 :].strip(_SPACE):
                raise HeaderError("TRAILING_NOMINAL_BYTES", base + pos + 1)
            values.append(value)
            break
        if spec[pos] != ord(","):
            raise HeaderError("EXPECTED_NOMINAL_DELIMITER", base + pos)
        values.append(value)
        pos += 1
    if len(set(values)) != len(values):
        raise HeaderError("DUPLICATE_NOMINAL_VALUE", base, "AMBIGUOUS")
    return sorted(values)


def parse_arff_header(raw: bytes) -> dict:
    """Return canonical columns and digest; inspect no bytes after @DATA."""
    columns: list[dict] = []
    name_counts: dict[str, int] = {}
    offset = 0
    data_seen = False
    for physical_line in io.BytesIO(raw):
        line = physical_line.rstrip(b"\r\n")
        leading = len(line) - len(line.lstrip(_SPACE))
        content = line[leading:]
        lower = content.lower()
        if not content or content.startswith(b"%"):
            offset += len(physical_line)
            continue
        if lower == b"@data":
            data_seen = True
            break
        if lower.startswith(b"@relation "):
            offset += len(physical_line)
            continue
        if not lower.startswith(b"@attribute"):
            raise HeaderError("UNKNOWN_HEADER_DIRECTIVE", offset + leading, "AMBIGUOUS")
        if len(content) == 10 or content[10] not in _SPACE:
            raise HeaderError("ATTRIBUTE_DIRECTIVE_DELIMITER", offset + leading + 10)
        name, pos = _name(content, 10, offset + leading)
        while pos < len(content) and content[pos] in _SPACE:
            pos += 1
        if pos == len(content):
            raise HeaderError("MISSING_ATTRIBUTE_TYPE", offset + leading + pos)
        spec = content[pos:].strip(_SPACE)
        if spec.startswith(b"{"):
            kind, values = "nominal", _nominal(spec, offset + leading + pos)
        elif spec.lower() in (b"numeric", b"real", b"integer"):
            kind, values = "numeric", None
        elif spec.lower() == b"string":
            kind, values = "string", None
        else:
            raise HeaderError("UNSUPPORTED_ATTRIBUTE_TYPE", offset + leading + pos, "AMBIGUOUS")
        occurrence = name_counts.get(name, 0)
        name_counts[name] = occurrence + 1
        columns.append({"name": name, "type": kind, "nominal_values": values, "occurrence": occurrence})
        offset += len(physical_line)
    if not data_seen:
        raise HeaderError("MISSING_DATA_DIRECTIVE", offset)
    if not columns:
        raise HeaderError("NO_ATTRIBUTES", offset)
    columns.sort(key=lambda column: (column["name"].encode("utf-8"), column["occurrence"]))
    return {"columns": columns, "canonical_schema_sha256": canonical_digest(columns),
            "header_sha256": hashlib.sha256(raw[: offset + len(physical_line)]).hexdigest()}
