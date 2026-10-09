"""Bounded VADG-1 ARFF Body Parser (Synthetic Scope Implementation).

Implements the frozen normative specification for:
    BOUNDED_VADG1_ARFF_BODY_SUBSET
under human-ratified policies B1 through B8.

This module provides an isolated, fail-closed, streaming ARFF parser
designed for exact canonical physical-row identity hashing and multiset
preservation (E3/E4).

Key architectural guarantees:
1. Strict fail-closed parsing; zero silent recovery or imputation.
2. Metamorphic chunk-partition invariance (from 1 byte to 64 KiB chunks).
3. Bounded resource ceilings: token, line, attribute, header, and serialization limits.
4. Policy B2 Alternative B: bounded canonical numeric value domain (|E_adj| <= 10,000, |E_lex| <= 15,000).
5. Canonical physical-row interface bound to scripts.successor_preparation.physical_row_canonical_r1.
"""

from __future__ import annotations

import builtins
import codecs
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import hashlib
import re
from typing import Any, Iterable, Iterator, Sequence
import unicodedata

from scripts.successor_preparation.physical_row_canonical_r1 import (
    Cell,
    exact_decimal,
    serialize_cell,
)

# -----------------------------------------------------------------------------
# Normative Constants and Resource Ceilings
# -----------------------------------------------------------------------------

DIALECT_NAME = "BOUNDED_VADG1_ARFF_BODY_SUBSET"
PARSER_IMPLEMENTATION_ID = "vadg1-bounded-arff-body-parser-v4"

# B4 & B2 Resource Bounds
MAX_GENERAL_TOKEN_BYTES = 1_048_576      # 1 MB general token ceiling
MAX_NUMERIC_TOKEN_BYTES = 4_096          # 4 KB numeric token ceiling
MAX_ROW_BYTES = 10_485_760               # 10 MB raw physical row ceiling
MAX_ATTRIBUTES = 10_000                  # 10,000 attributes ceiling
MAX_HEADER_BYTES = 1_048_576             # 1 MB header ceiling
MAX_SERIALIZATION_ROW_BYTES = 15_728_640 # 15 MB canonical row buffer ceiling

# B2 Numeric Bounds (Alternative B)
MAX_COEFF_DIGITS = 4_000                 # Maximum coefficient digits
MAX_LEXICAL_EXPONENT = 15_000            # Maximum absolute lexical exponent
MAX_ADJUSTED_EXPONENT = 10_000           # Maximum absolute adjusted exponent for nonzero


# -----------------------------------------------------------------------------
# Typed Exception Hierarchy
# -----------------------------------------------------------------------------

class ArffParserError(Exception):
    """Base exception for all VADG-1 ARFF parser errors."""

    def __init__(self, message: str, line_number: int | None = None, column_number: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.line_number = line_number
        self.column_number = column_number

    def __str__(self) -> str:
        loc = []
        if self.line_number is not None:
            loc.append(f"line {self.line_number}")
        if self.column_number is not None:
            loc.append(f"col {self.column_number}")
        prefix = f"[{', '.join(loc)}] " if loc else ""
        return f"{prefix}{self.message}"


class UnterminatedQuotedStringError(ArffParserError):
    """Raised when a quoted string reaches EOF or an illegal raw newline."""
    pass


# Normative alias for UnterminatedQuotedStringError
UnterminatedQuoteError = UnterminatedQuotedStringError


class TrailingEscapeError(UnterminatedQuotedStringError):
    """Raised when an escape backslash appears at EOF inside a quoted string."""
    pass


class UnsupportedEscapeError(ArffParserError):
    """Raised when an escape sequence outside the approved set is encountered."""
    pass


class TokenLimitExceededError(ArffParserError):
    """Raised when a token exceeds 1 MB general or 4 KB numeric ceiling."""
    pass


class RowLimitExceededError(ArffParserError):
    """Raised when a physical row exceeds 10 MB ceiling."""
    pass


class AttributeLimitExceededError(ArffParserError):
    """Raised when attribute declarations exceed 10,000 ceiling."""
    pass


class HeaderLimitExceededError(ArffParserError):
    """Raised when header content exceeds 1 MB ceiling."""
    pass


class SerializationLimitExceededError(ArffParserError):
    """Raised when canonical serialized row exceeds 15 MB ceiling."""
    pass


class UnsupportedInstanceWeightError(ArffParserError):
    """Raised when trailing ARFF instance-weight syntax is encountered (Policy B1)."""
    pass


class UnsupportedDateAttributeError(ArffParserError):
    """Raised when native ARFF date attribute is declared (Policy B3)."""
    pass


class UnsupportedFeatureError(ArffParserError):
    """Raised when relational or other unsupported ARFF feature is declared (Policy B6)."""
    pass


class InvalidNumericError(ArffParserError, ValueError):
    """Raised when a numeric token is nonfinite, malformed, or out of domain (Policy B2/B7)."""
    pass


class SparseMissingDefaultError(ArffParserError):
    """Raised when a sparse row omits a string attribute with no defined default (Policy B5)."""
    pass


class DuplicateAttributeError(ArffParserError):
    """Raised when an attribute name is declared more than once in the header."""
    pass


class MismatchedFieldCountError(ArffParserError):
    """Raised when a dense row contains fewer or more fields than declared attributes."""
    pass


class SparseIndexOrderError(ArffParserError):
    """Raised when sparse row attribute indices are not strictly monotonically ascending."""
    pass


class DuplicateSparseIndexError(ArffParserError):
    """Raised when a sparse row contains duplicate attribute indices."""
    pass


class IndexOutOfBoundsError(ArffParserError, IndexError):
    """Raised when a sparse row attribute index is outside [0, attribute_count - 1]."""
    pass


class InvalidNominalValueError(ArffParserError, ValueError):
    """Raised when a nominal field value is not in the declared nominal domain."""
    pass


class ArffSyntaxError(ArffParserError, builtins.SyntaxError):
    """Raised on general ARFF grammar syntax errors."""
    pass


# Alias for compatibility with tests expecting SyntaxError
SyntaxError = ArffSyntaxError


# -----------------------------------------------------------------------------
# Data Models
# -----------------------------------------------------------------------------

@dataclass(frozen=True)
class Attribute:
    """Declared ARFF attribute schema."""
    index: int
    name: str
    type: str  # 'numeric', 'nominal', 'string'
    nominal_values: tuple[str, ...] | None = None
    ignored: bool = False


@dataclass(frozen=True)
class Schema:
    """Complete ARFF relation schema."""
    relation_name: str
    attributes: tuple[Attribute, ...]
    canonical_attributes: tuple[Attribute, ...]

    def get_attribute(self, index: int) -> Attribute:
        if index < 0 or index >= len(self.attributes):
            raise IndexOutOfBoundsError(f"attribute index {index} out of range [0, {len(self.attributes)-1}]")
        return self.attributes[index]


@dataclass(frozen=True)
class ParsedRow:
    """Represents a fully validated and parsed ARFF physical row."""
    row_index: int
    logical_line_number: int
    cells: tuple[Cell, ...]             # Source column order
    canonical_cells: tuple[Cell, ...]   # Canonical schema column order
    canonical_bytes: bytes              # Canonical serialized physical-row bytes
    row_hash: str                       # SHA-256 hex digest of canonical_bytes


# -----------------------------------------------------------------------------
# B2 Numeric Validator (Alternative B)
# -----------------------------------------------------------------------------

_NUMERIC_PATTERN = re.compile(
    r"^[+-]?(?:(?:\d+(?:\.\d*)?)|(?:\.\d+))(?:[eE][+-]?\d+)?$"
)

def validate_and_canonicalize_numeric(token: str, line_no: int | None = None) -> str:
    """Validate a numeric token under Policy B2 Alternative B and return canonical string.

    Stages:
    1. Check byte length <= 4,096 bytes.
    2. Check lexical syntax (disallow nonfinite NaN/Inf, non-numeric syntax).
    3. Check significant coefficient digits <= 4,000.
    4. Check lexical exponent |E_lex| <= 15,000.
    5. Evaluate semantic value:
       - Mathematical zero normalizes to '0'.
       - Nonzero must satisfy |E_adjusted| <= 10,000.
       - Return representation-independent exact_decimal string.
    """
    token_stripped = token.strip()
    raw_bytes = token_stripped.encode("utf-8")

    # Stage 1: Numeric token length check
    if len(raw_bytes) > MAX_NUMERIC_TOKEN_BYTES:
        raise TokenLimitExceededError(
            f"numeric token length {len(raw_bytes)} B exceeds {MAX_NUMERIC_TOKEN_BYTES} B limit",
            line_number=line_no,
        )

    # Check nonfinite spellings (Policy B7)
    lower_token = token_stripped.lower()
    if lower_token in ("nan", "inf", "+inf", "-inf", "infinity", "+infinity", "-infinity"):
        raise InvalidNumericError(f"nonfinite numeric token {token_stripped!r} rejected", line_number=line_no)

    # Stage 2: Lexical syntax validation
    if not _NUMERIC_PATTERN.match(token_stripped):
        raise InvalidNumericError(f"invalid numeric syntax: {token_stripped!r}", line_number=line_no)

    # Decompose into coefficient and exponent parts
    exp_split = re.split(r"[eE]", token_stripped, maxsplit=1)
    coeff_part = exp_split[0]
    exp_part = exp_split[1] if len(exp_split) > 1 else None

    # Count coefficient digits (Stage 3)
    coeff_digits_count = sum(1 for c in coeff_part if c.isdigit())
    if coeff_digits_count > MAX_COEFF_DIGITS:
        raise InvalidNumericError(
            f"coefficient digit count {coeff_digits_count} exceeds {MAX_COEFF_DIGITS} limit",
            line_number=line_no,
        )

    # Check lexical exponent magnitude (Stage 4)
    if exp_part is not None:
        try:
            e_lex = int(exp_part)
        except ValueError as exc:
            raise InvalidNumericError(f"malformed lexical exponent: {exp_part!r}", line_number=line_no) from exc
        if abs(e_lex) > MAX_LEXICAL_EXPONENT:
            raise InvalidNumericError(
                f"lexical exponent |{e_lex}| exceeds {MAX_LEXICAL_EXPONENT} limit",
                line_number=line_no,
            )

    # Stage 5: Semantic evaluation
    try:
        dec = Decimal(token_stripped)
    except InvalidOperation as exc:
        raise InvalidNumericError(f"invalid decimal token: {token_stripped!r}", line_number=line_no) from exc

    if not dec.is_finite():
        raise InvalidNumericError(f"nonfinite decimal value: {token_stripped!r}", line_number=line_no)

    # Zero always maps to canonical "0" once lexical bounds pass
    if dec.is_zero():
        return "0"

    # Nonzero: check adjusted exponent bound
    adj_exp = dec.adjusted()
    if abs(adj_exp) > MAX_ADJUSTED_EXPONENT:
        raise InvalidNumericError(
            f"adjusted exponent |{adj_exp}| exceeds {MAX_ADJUSTED_EXPONENT} limit",
            line_number=line_no,
        )

    # Canonical representation via exact_decimal()
    return exact_decimal(token_stripped)


# -----------------------------------------------------------------------------
# Streaming Line and Token Extraction
# -----------------------------------------------------------------------------

def _unescape_quoted_field(text: str, quote_char: str, line_no: int | None = None) -> str:
    """Decode supported escape sequences in a quoted field string.

    Supported escapes: \\n, \\r, \\t, \\', \\", \\\\
    All other escapes fail closed with UnsupportedEscapeError.
    """
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if 0xD800 <= ord(ch) <= 0xDFFF:
            raise ArffSyntaxError(f"illegal Unicode surrogate code point U+{ord(ch):04X}", line_number=line_no)
        if ch == "\\":
            if i + 1 >= n:
                raise TrailingEscapeError("trailing escape backslash in quoted field", line_number=line_no)
            next_ch = text[i + 1]
            if next_ch == "n":
                out.append("\n")
            elif next_ch == "r":
                out.append("\r")
            elif next_ch == "t":
                out.append("\t")
            elif next_ch == "\\":
                out.append("\\")
            elif next_ch == "'":
                out.append("'")
            elif next_ch == '"':
                out.append('"')
            else:
                raise UnsupportedEscapeError(f"unsupported escape sequence '\\{next_ch}'", line_number=line_no)
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _split_dense_fields(line: str, line_no: int | None = None) -> list[Cell]:
    """Split a dense ARFF row into Cell objects while enforcing quoting and escape rules."""
    fields: list[Cell] = []
    chars: list[str] = []
    quote: str | None = None
    quoted = False
    after_quote = False
    in_escape = False
    i = 0
    n = len(line)

    while i < n:
        ch = line[i]
        if 0xD800 <= ord(ch) <= 0xDFFF:
            raise ArffSyntaxError(f"illegal Unicode surrogate code point U+{ord(ch):04X}", line_number=line_no)
        if quote:
            if in_escape:
                chars.append(ch)
                in_escape = False
            elif ch == "\\":
                chars.append(ch)
                in_escape = True
            elif ch == quote:
                quote = None
                after_quote = True
            else:
                chars.append(ch)
        elif ch == ",":
            if in_escape:
                raise ArffSyntaxError("escape backslash outside quoted field", line_number=line_no)
            field_raw = "".join(chars)
            if quoted:
                unescaped = _unescape_quoted_field(field_raw, '"' if field_raw.startswith('"') else "'", line_no)
                fields.append(Cell(unescaped, missing=False))
            else:
                stripped = field_raw.strip()
                # Check for instance weight annotation in unquoted field
                if stripped.startswith("{") and stripped.endswith("}"):
                    raise UnsupportedInstanceWeightError(
                        f"trailing ARFF instance-weight syntax rejected: {stripped!r}",
                        line_number=line_no,
                    )
                if stripped == "?":
                    fields.append(Cell(None, missing=True))
                else:
                    fields.append(Cell(stripped, missing=False))
            chars.clear()
            quoted = False
            after_quote = False
        elif ch in ("'", '"') and not "".join(chars).strip() and not after_quote:
            chars.clear()
            quote = ch
            quoted = True
        elif after_quote:
            if not ch.isspace():
                # Characters immediately following a closing quote before a comma
                raise ArffSyntaxError(f"unexpected character after quoted field: {ch!r}", line_number=line_no)
        elif ch == "\\":
            raise ArffSyntaxError("escape backslash outside quoted field", line_number=line_no)
        else:
            chars.append(ch)
        i += 1

    if quote or in_escape:
        raise UnterminatedQuotedStringError("unterminated quoted string reaching end of line", line_number=line_no)

    field_raw = "".join(chars)
    if quoted:
        unescaped = _unescape_quoted_field(field_raw, '"' if field_raw.startswith('"') else "'", line_no)
        fields.append(Cell(unescaped, missing=False))
    else:
        stripped = field_raw.strip()
        if stripped.startswith("{") and stripped.endswith("}"):
            raise UnsupportedInstanceWeightError(
                f"trailing ARFF instance-weight syntax rejected: {stripped!r}",
                line_number=line_no,
            )
        if stripped == "?":
            fields.append(Cell(None, missing=True))
        else:
            fields.append(Cell(stripped, missing=False))

    return fields


def _split_sparse_row(line: str, schema: Schema, line_no: int | None = None) -> list[Cell]:
    """Parse a sparse ARFF row into Cell objects matching the declared schema."""
    stripped = line.strip()
    if not stripped.startswith("{") or not stripped.endswith("}"):
        raise ArffSyntaxError("malformed sparse row syntax; must begin with '{' and end with '}'", line_number=line_no)

    inner = stripped[1:-1].strip()

    # Initialize all cells with appropriate defaults or None
    cells: list[Cell | None] = [None] * len(schema.attributes)
    specified_indices: set[int] = set()
    last_index = -1

    if inner:
        # Split sparse items by comma outside quotes
        items: list[str] = []
        item_chars: list[str] = []
        quote: str | None = None
        escaped = False

        for ch in inner:
            if 0xD800 <= ord(ch) <= 0xDFFF:
                raise ArffSyntaxError(f"illegal Unicode surrogate code point U+{ord(ch):04X}", line_number=line_no)
            if escaped:
                item_chars.append(ch)
                escaped = False
            elif quote and ch == "\\":
                item_chars.append(ch)
                escaped = True
            elif quote and ch == quote:
                item_chars.append(ch)
                quote = None
            elif not quote and ch in ("'", '"'):
                item_chars.append(ch)
                quote = ch
            elif not quote and ch == ",":
                items.append("".join(item_chars).strip())
                item_chars.clear()
            else:
                item_chars.append(ch)

        if quote or escaped:
            raise UnterminatedQuotedStringError("unclosed quote in sparse row", line_number=line_no)
        if item_chars:
            items.append("".join(item_chars).strip())

        for item in items:
            if not item:
                continue
            # Split into index and value
            # Note: value may be quoted, e.g. "1 'explicit_text'"
            match = re.match(r"^(\S+)\s+(.+)$", item)
            if not match:
                raise ArffSyntaxError(f"invalid sparse item syntax: {item!r}", line_number=line_no)
            idx_str, val_str = match.group(1), match.group(2).strip()

            if not idx_str.isdigit() and not (idx_str.startswith("-") and idx_str[1:].isdigit()):
                raise ArffSyntaxError(f"invalid sparse attribute index: {idx_str!r}", line_number=line_no)

            idx = int(idx_str)

            # Check index bounds
            if idx < 0 or idx >= len(schema.attributes):
                raise IndexOutOfBoundsError(
                    f"sparse attribute index {idx} out of bounds [0, {len(schema.attributes)-1}]",
                    line_number=line_no,
                )

            # Check order and duplicates
            if idx in specified_indices:
                raise DuplicateSparseIndexError(f"duplicate sparse index {idx}", line_number=line_no)
            if idx <= last_index:
                raise SparseIndexOrderError(
                    f"sparse index {idx} not in ascending order (previous: {last_index})",
                    line_number=line_no,
                )

            specified_indices.add(idx)
            last_index = idx

            # Parse value
            parsed_cells = _split_dense_fields(val_str, line_no)
            if len(parsed_cells) != 1:
                raise ArffSyntaxError(f"invalid sparse value expression: {val_str!r}", line_number=line_no)
            cells[idx] = parsed_cells[0]

    # Fill omitted attributes and enforce Policy B5
    result: list[Cell] = []
    for i, attr in enumerate(schema.attributes):
        if cells[i] is not None:
            result.append(cells[i])
        else:
            # Attribute is omitted
            if attr.type == "string":
                # Policy B5: Fail closed on sparse omitted string attributes
                raise SparseMissingDefaultError(
                    f"sparse record omits string attribute {attr.name!r} with no defined default",
                    line_number=line_no,
                )
            elif attr.type == "numeric":
                result.append(Cell("0", missing=False))
            elif attr.type == "nominal":
                if not attr.nominal_values:
                    raise ArffSyntaxError(
                        f"nominal attribute {attr.name!r} has empty domain for sparse default",
                        line_number=line_no,
                    )
                result.append(Cell(attr.nominal_values[0], missing=False))
            else:
                raise UnsupportedFeatureError(
                    f"unsupported attribute type {attr.type!r} for sparse default",
                    line_number=line_no,
                )

    return result


# -----------------------------------------------------------------------------
# Header / Schema Parser
# -----------------------------------------------------------------------------

def _parse_nominal_domain(text: str, line_no: int | None = None) -> list[str]:
    """Parse nominal domain tokens from inside braces {a, b, 'c d'}."""
    stripped = text.strip()
    if not stripped.startswith("{") or not stripped.endswith("}"):
        raise ArffSyntaxError(f"malformed nominal domain specification: {text!r}", line_number=line_no)
    content = stripped[1:-1].strip()
    if not content:
        raise ArffSyntaxError("empty nominal domain definition rejected", line_number=line_no)

    tokens: list[str] = []
    cur: list[str] = []
    quote: str | None = None
    escaped = False

    for ch in content:
        if escaped:
            cur.append(ch)
            escaped = False
        elif quote and ch == "\\":
            cur.append(ch)
            escaped = True
        elif quote and ch == quote:
            quote = None
        elif not quote and ch in ("'", '"'):
            quote = ch
        elif not quote and ch == ",":
            tokens.append("".join(cur).strip())
            cur.clear()
        else:
            cur.append(ch)

    if quote or escaped:
        raise UnterminatedQuotedStringError("unclosed quote in nominal domain definition", line_number=line_no)
    tokens.append("".join(cur).strip())

    cleaned = [t.strip("'\"") for t in tokens if t]
    if not cleaned:
        raise ArffSyntaxError("empty nominal domain definition rejected", line_number=line_no)
    return cleaned


def _parse_attribute_directive(line: str, current_index: int, line_no: int | None = None) -> Attribute:
    """Parse an @attribute line into an Attribute schema object."""
    # Pattern: @attribute <name> <type_or_spec>
    body = line[len("@attribute"):].strip()

    # Parse attribute name (can be quoted or unquoted)
    name: str
    rest: str
    if body.startswith("'") or body.startswith('"'):
        q = body[0]
        end_q = body.find(q, 1)
        if end_q == -1:
            raise UnterminatedQuotedStringError("unterminated quoted attribute name", line_number=line_no)
        name = body[1:end_q]
        rest = body[end_q + 1:].strip()
    else:
        parts = body.split(maxsplit=1)
        if len(parts) < 2:
            raise ArffSyntaxError(f"malformed attribute declaration: {line!r}", line_number=line_no)
        name = parts[0]
        rest = parts[1].strip()

    type_lower = rest.lower()

    # Policy B3: Reject native date declarations
    if type_lower.startswith("date"):
        raise UnsupportedDateAttributeError(
            f"native ARFF date attribute {name!r} rejected under Policy B3",
            line_number=line_no,
        )

    # Policy B6: Reject relational declarations
    if type_lower.startswith("relational"):
        raise UnsupportedFeatureError(
            f"relational attribute {name!r} rejected under Policy B6",
            line_number=line_no,
        )

    if type_lower in ("numeric", "integer", "real"):
        return Attribute(index=current_index, name=name, type="numeric")
    elif type_lower == "string":
        return Attribute(index=current_index, name=name, type="string")
    elif rest.startswith("{"):
        nominal_vals = _parse_nominal_domain(rest, line_no)
        return Attribute(
            index=current_index,
            name=name,
            type="nominal",
            nominal_values=tuple(nominal_vals),
        )
    else:
        raise UnsupportedFeatureError(
            f"unsupported attribute type/feature in declaration: {rest!r}",
            line_number=line_no,
        )


# -----------------------------------------------------------------------------
# Main Bounded ARFF Body Parser Engine
# -----------------------------------------------------------------------------

class ArffBodyParser:
    """Incremental streaming ARFF body parser adhering to BOUNDED_VADG1_ARFF_BODY_SUBSET."""

    def __init__(self, canonical_column_ordering: Sequence[str] | None = None) -> None:
        self.explicit_canonical_ordering = list(canonical_column_ordering) if canonical_column_ordering else None
        self._schema: Schema | None = None
        self._in_data_section = False
        self._logical_line_number = 1
        self._header_byte_count = 0
        self._row_count = 0

    @property
    def schema(self) -> Schema:
        if self._schema is None:
            raise ArffParserError("schema has not been parsed yet")
        return self._schema

    def _process_data_row(self, line: str, line_no: int) -> ParsedRow:
        """Validate and construct a ParsedRow from a single raw data line."""
        assert self._schema is not None

        # Dense vs Sparse row parsing
        stripped = line.strip()
        if stripped.startswith("{"):
            raw_cells = _split_sparse_row(stripped, self._schema, line_no)
        else:
            raw_cells = _split_dense_fields(stripped, line_no)
            if len(raw_cells) != len(self._schema.attributes):
                raise MismatchedFieldCountError(
                    f"row field count {len(raw_cells)} does not match attribute count {len(self._schema.attributes)}",
                    line_number=line_no,
                )

        # Validate typed cells against schema
        validated_cells: list[Cell] = []
        for attr, cell in zip(self._schema.attributes, raw_cells):
            if cell.value is not None:
                val_bytes = cell.value.encode("utf-8")
                if len(val_bytes) > MAX_GENERAL_TOKEN_BYTES:
                    raise TokenLimitExceededError(
                        f"token byte length {len(val_bytes)} B exceeds {MAX_GENERAL_TOKEN_BYTES} B limit",
                        line_number=line_no,
                    )

            if attr.type == "numeric":
                if cell.missing:
                    validated_cells.append(cell)
                else:
                    assert cell.value is not None
                    norm_num = validate_and_canonicalize_numeric(cell.value, line_no)
                    validated_cells.append(Cell(norm_num, missing=False))
            elif attr.type == "nominal":
                if cell.missing:
                    validated_cells.append(cell)
                else:
                    assert cell.value is not None
                    if attr.nominal_values and cell.value not in attr.nominal_values:
                        raise InvalidNominalValueError(
                            f"nominal value {cell.value!r} not in declared domain {attr.nominal_values}",
                            line_number=line_no,
                        )
                    validated_cells.append(cell)
            elif attr.type == "string":
                if cell.missing:
                    validated_cells.append(cell)
                else:
                    assert cell.value is not None
                    if any(0xD800 <= ord(c) <= 0xDFFF for c in cell.value):
                        raise ArffSyntaxError("string attribute contains illegal Unicode surrogate code points", line_number=line_no)
                    norm_str = unicodedata.normalize("NFC", cell.value)
                    validated_cells.append(Cell(norm_str, missing=False))
            else:
                raise UnsupportedFeatureError(f"unsupported attribute type: {attr.type!r}", line_number=line_no)

        # Reorder to canonical schema order
        # Map by attribute name
        cell_by_name = {attr.name: cell for attr, cell in zip(self._schema.attributes, validated_cells)}
        canonical_cells = tuple(cell_by_name[c_attr.name] for c_attr in self._schema.canonical_attributes if not c_attr.ignored)

        # Canonical serialization via physical_row_canonical_r1
        serialized_pieces: list[bytes] = []
        for c_attr in self._schema.canonical_attributes:
            if c_attr.ignored:
                continue
            c_cell = cell_by_name[c_attr.name]
            try:
                piece = serialize_cell(c_attr.name, c_attr.type, c_cell)
            except UnicodeEncodeError as exc:
                raise ArffSyntaxError(f"Unicode encoding error during cell canonicalization: {exc}", line_number=line_no) from exc
            serialized_pieces.append(piece)

        canonical_bytes = b"".join(serialized_pieces)
        if len(canonical_bytes) > MAX_SERIALIZATION_ROW_BYTES:
            raise SerializationLimitExceededError(
                f"canonical row serialization length {len(canonical_bytes)} B exceeds {MAX_SERIALIZATION_ROW_BYTES} B limit",
                line_number=line_no,
            )

        row_hash = hashlib.sha256(canonical_bytes).hexdigest()

        parsed_row = ParsedRow(
            row_index=self._row_count,
            logical_line_number=line_no,
            cells=tuple(validated_cells),
            canonical_cells=canonical_cells,
            canonical_bytes=canonical_bytes,
            row_hash=row_hash,
        )
        self._row_count += 1
        return parsed_row

    def parse_stream(self, byte_stream: Iterable[bytes]) -> Iterator[ParsedRow]:
        """Streamingly ingest byte chunks and yield verified ParsedRow instances."""
        decoder = codecs.getincrementaldecoder("utf-8")("strict")

        line_chars: list[str] = []
        line_bytes_count = 0
        in_quote: str | None = None
        in_escape = False
        in_comment = False
        pending_cr = False
        pending_cr_in_header = False

        relation_name: str | None = None
        attributes: list[Attribute] = []
        attribute_names_seen: set[str] = set()

        for chunk in byte_stream:
            # Decode chunk to text incrementally (validates strict UTF-8)
            text = decoder.decode(chunk, final=False)

            for ch in text:
                ch_bytes_len = len(ch.encode("utf-8"))

                # Handle CRLF across boundary: if pending_cr is True and ch is '\n', consume as CRLF
                if pending_cr:
                    pending_cr = False
                    if ch == "\n":
                        if pending_cr_in_header:
                            pending_cr_in_header = False
                            self._header_byte_count += 1
                            if self._header_byte_count > MAX_HEADER_BYTES:
                                raise HeaderLimitExceededError(
                                    f"header size {self._header_byte_count} B exceeds {MAX_HEADER_BYTES} B limit",
                                    line_number=self._logical_line_number,
                                )
                        # CRLF completed; skip adding \n to next line
                        continue
                    else:
                        pending_cr_in_header = False
                    # Else bare CR already terminated previous line; ch belongs to current line

                # Accumulate header bytes while in header section
                if not self._in_data_section:
                    self._header_byte_count += ch_bytes_len
                    if self._header_byte_count > MAX_HEADER_BYTES:
                        raise HeaderLimitExceededError(
                            f"header size {self._header_byte_count} B exceeds {MAX_HEADER_BYTES} B limit",
                            line_number=self._logical_line_number,
                        )

                # Inside quotes: check for raw newlines (fail-closed under B4)
                if in_quote is not None:
                    if ch in ("\n", "\r"):
                        raise UnterminatedQuotedStringError(
                            "raw newline inside quoted string violates bounded single-line contract",
                            line_number=self._logical_line_number,
                        )
                    if in_escape:
                        line_chars.append(ch)
                        line_bytes_count += ch_bytes_len
                        in_escape = False
                    elif ch == "\\":
                        line_chars.append(ch)
                        line_bytes_count += ch_bytes_len
                        in_escape = True
                    elif ch == in_quote:
                        line_chars.append(ch)
                        line_bytes_count += ch_bytes_len
                        in_quote = None
                    else:
                        line_chars.append(ch)
                        line_bytes_count += ch_bytes_len

                    if line_bytes_count > MAX_ROW_BYTES:
                        raise RowLimitExceededError(
                            f"physical row byte length exceeds {MAX_ROW_BYTES} limit",
                            line_number=self._logical_line_number,
                        )
                    continue

                # Inside comment: comments run strictly from unquoted '%' to newline or EOF.
                # Quotes, backslashes, and bibliographic citations within comments NEVER toggle
                # quote state machine or cause UnterminatedQuotedStringError (CANARY-DEF-01 Remediation).
                if in_comment:
                    if ch == "\r":
                        in_comment = False
                        pending_cr = True
                        if not self._in_data_section:
                            pending_cr_in_header = True
                        raw_line = "".join(line_chars)
                        current_line_no = self._logical_line_number
                        self._logical_line_number += 1
                        line_chars.clear()
                        line_bytes_count = 0

                        row = self._handle_completed_line(
                            raw_line,
                            current_line_no,
                            relation_name,
                            attributes,
                            attribute_names_seen,
                        )
                        if row is not None:
                            yield row
                    elif ch == "\n":
                        in_comment = False
                        raw_line = "".join(line_chars)
                        current_line_no = self._logical_line_number
                        self._logical_line_number += 1
                        line_chars.clear()
                        line_bytes_count = 0

                        row = self._handle_completed_line(
                            raw_line,
                            current_line_no,
                            relation_name,
                            attributes,
                            attribute_names_seen,
                        )
                        if row is not None:
                            yield row
                    else:
                        line_bytes_count += ch_bytes_len
                        if line_bytes_count > MAX_ROW_BYTES:
                            raise RowLimitExceededError(
                                f"physical row byte length exceeds {MAX_ROW_BYTES} limit",
                                line_number=self._logical_line_number,
                            )
                    continue

                # Outside quotes: check comments, quotes, line delimiters, or normal characters
                if ch == "%":
                    in_comment = True
                    line_bytes_count += ch_bytes_len
                elif ch in ("'", '"'):
                    in_quote = ch
                    line_chars.append(ch)
                    line_bytes_count += ch_bytes_len
                elif ch == "\r":
                    # Carriage return outside quotes: delimiter! Set pending_cr to check for CRLF
                    pending_cr = True
                    if not self._in_data_section:
                        pending_cr_in_header = True
                    raw_line = "".join(line_chars)
                    current_line_no = self._logical_line_number
                    self._logical_line_number += 1
                    line_chars.clear()
                    line_bytes_count = 0

                    # Process completed line
                    row = self._handle_completed_line(
                        raw_line,
                        current_line_no,
                        relation_name,
                        attributes,
                        attribute_names_seen,
                    )
                    if row is not None:
                        yield row
                elif ch == "\n":
                    # Line feed outside quotes: delimiter!
                    raw_line = "".join(line_chars)
                    current_line_no = self._logical_line_number
                    self._logical_line_number += 1
                    line_chars.clear()
                    line_bytes_count = 0

                    row = self._handle_completed_line(
                        raw_line,
                        current_line_no,
                        relation_name,
                        attributes,
                        attribute_names_seen,
                    )
                    if row is not None:
                        yield row
                else:
                    line_chars.append(ch)
                    line_bytes_count += ch_bytes_len

                if line_bytes_count > MAX_ROW_BYTES:
                    raise RowLimitExceededError(
                        f"physical row byte length exceeds {MAX_ROW_BYTES} limit",
                        line_number=self._logical_line_number,
                    )

        # Stream end: flush final decoder bytes
        final_text = decoder.decode(b"", final=True)
        if final_text:
            for ch in final_text:
                ch_bytes_len = len(ch.encode("utf-8"))
                if not self._in_data_section:
                    self._header_byte_count += ch_bytes_len
                    if self._header_byte_count > MAX_HEADER_BYTES:
                        raise HeaderLimitExceededError(
                            f"header size {self._header_byte_count} B exceeds {MAX_HEADER_BYTES} B limit",
                            line_number=self._logical_line_number,
                        )
                if in_quote is not None:
                    if ch in ("\n", "\r"):
                        raise UnterminatedQuotedStringError("raw newline in quotes at EOF", line_number=self._logical_line_number)
                line_chars.append(ch)

        # Enforce EOF invariants
        if in_escape:
            raise TrailingEscapeError("trailing escape backslash at EOF", line_number=self._logical_line_number)
        if in_quote is not None:
            raise UnterminatedQuoteError(
                "unterminated quoted string reaching EOF",
                line_number=self._logical_line_number,
            )

        # Flush any remaining line
        if line_chars:
            raw_line = "".join(line_chars)
            current_line_no = self._logical_line_number
            row = self._handle_completed_line(
                raw_line,
                current_line_no,
                relation_name,
                attributes,
                attribute_names_seen,
            )
            if row is not None:
                yield row

    def _handle_completed_line(
        self,
        raw_line: str,
        line_no: int,
        relation_name: str | None,
        attributes: list[Attribute],
        attribute_names_seen: set[str],
    ) -> ParsedRow | None:
        """Process a completed line in either header or data state."""
        stripped = raw_line.strip()

        # Comments and blank lines are ignored
        if not stripped or stripped.startswith("%"):
            return None

        if not self._in_data_section:
            # Header section
            lower_line = stripped.lower()
            if lower_line.startswith("@relation"):
                parts = stripped.split(maxsplit=1)
                if len(parts) < 2:
                    raise ArffSyntaxError("malformed @relation directive", line_number=line_no)
                rel_name = parts[1].strip().strip("'\"")
                # Store relation name
                self._current_relation_name = rel_name
                return None
            elif lower_line.startswith("@attribute"):
                if len(attributes) >= MAX_ATTRIBUTES:
                    raise AttributeLimitExceededError(
                        f"attribute count exceeds {MAX_ATTRIBUTES} limit",
                        line_number=line_no,
                    )
                attr = _parse_attribute_directive(stripped, len(attributes), line_no)
                if attr.name in attribute_names_seen:
                    raise DuplicateAttributeError(f"duplicate attribute name: {attr.name!r}", line_number=line_no)
                attribute_names_seen.add(attr.name)
                attributes.append(attr)
                return None
            elif lower_line.startswith("@data"):
                # Transition to data section
                rel_name = getattr(self, "_current_relation_name", "unnamed_relation")
                attr_tuple = tuple(attributes)

                # Determine canonical attribute order
                if self.explicit_canonical_ordering:
                    # Order explicitly specified
                    canonical_order = []
                    attr_map = {a.name: a for a in attr_tuple}
                    for name in self.explicit_canonical_ordering:
                        if name in attr_map:
                            canonical_order.append(attr_map[name])
                    canonical_tuple = tuple(canonical_order)
                else:
                    # Alphabetical canonical schema ordering
                    canonical_tuple = tuple(sorted(attr_tuple, key=lambda a: a.name))

                self._schema = Schema(
                    relation_name=rel_name,
                    attributes=attr_tuple,
                    canonical_attributes=canonical_tuple,
                )
                self._in_data_section = True
                return None
            else:
                # Content before @data that is not a comment or known directive
                raise ArffSyntaxError(f"unrecognized directive or premature data before @data: {stripped!r}", line_number=line_no)
        else:
            # Data section
            return self._process_data_row(raw_line, line_no)

    def parse_bytes(self, data: bytes, chunk_size: int = 65536) -> list[ParsedRow]:
        """Convenience method to parse bytes in fixed chunks."""
        chunks = (data[i : i + chunk_size] for i in range(0, len(data), chunk_size)) if data else [b""]
        return list(self.parse_stream(chunks))
