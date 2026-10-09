"""Physical-row canonicalization implementation for the frozen R5 identity contract.

This module contains no network or artifact-writing code. Quoting and missing-value
provenance are retained until serialization; a decoded string alone cannot tell a
literal question mark from ARFF's unquoted missing marker.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Sequence
import unicodedata


IMPLEMENTATION_ID = "physical-row-canonical-r1"


@dataclass(frozen=True)
class Cell:
    value: str | None
    missing: bool = False


def exact_decimal(value: str) -> str:
    try:
        decimal = Decimal(value.strip())
    except InvalidOperation as exc:
        raise ValueError(f"invalid numeric token: {value!r}") from exc
    if not decimal.is_finite():
        raise ValueError(f"non-finite numeric token: {value!r}")
    if decimal.is_zero():
        return "0"
    sign, digits, exponent = decimal.as_tuple()
    digits = list(digits)
    while digits[-1] == 0:
        digits.pop()
        exponent += 1
    # Constructing Decimal from a tuple and converting to text do not use the
    # process's Decimal context, even for very long coefficients.
    return str(Decimal((sign, tuple(digits), exponent)))


def _field(value: str) -> str:
    return f"{len(value.encode('utf-8'))}:{value}"


def serialize_cell(column_name: str, column_type: str, cell: Cell | str | None) -> bytes:
    if isinstance(cell, Cell):
        missing, value = cell.missing, cell.value
    else:
        missing, value = cell is None or cell == "?", cell
    if missing:
        tag, normalized = "MISSING", ""
    else:
        if value is None:
            raise ValueError("non-missing cell has no value")
        tag = "VALUE"
        normalized = exact_decimal(value) if column_type == "numeric" else unicodedata.normalize("NFC", value)
    text = "".join(_field(v) for v in (column_name, column_type, tag, normalized))
    return text.encode("utf-8")


def _split_fields(line: str) -> list[Cell]:
    """Split a dense ARFF/CSV data row while retaining quote provenance.

    Delimiters and whitespace outside quotes are syntax. Quoted whitespace is
    source value content. Malformed rows fail closed.
    """
    fields: list[Cell] = []
    chars: list[str] = []
    quote: str | None = None
    quoted = False
    after_quote = False
    i = 0
    while i < len(line):
        ch = line[i]
        if quote:
            if ch == "\\":
                if i + 1 >= len(line):
                    raise ValueError("trailing escape in quoted field")
                next_char = line[i + 1]
                if next_char in (quote, "\\"):
                    chars.append(next_char)
                    i += 2
                    continue
                # Other escape forms need an explicit frozen parsing rule.
                raise ValueError(f"unsupported quoted escape: {next_char!r}")
            if ch == quote:
                quote = None
                after_quote = True
            else:
                chars.append(ch)
        elif ch == ",":
            value = "".join(chars) if quoted else "".join(chars).strip()
            fields.append(Cell(None, True) if not quoted and value == "?" else Cell(value))
            chars, quoted, after_quote = [], False, False
        elif ch in ("'", '"') and not "".join(chars).strip() and not after_quote:
            chars.clear()
            quote = ch
            quoted = True
        elif after_quote:
            if not ch.isspace():
                raise ValueError("unexpected characters after quoted field")
        else:
            chars.append(ch)
        i += 1
    if quote:
        raise ValueError("unclosed quoted field")
    value = "".join(chars) if quoted else "".join(chars).strip()
    fields.append(Cell(None, True) if not quoted and value == "?" else Cell(value))
    return fields


def _split_sparse_items(text: str) -> list[str]:
    items: list[str] = []
    start = 0
    quote: str | None = None
    escaped = False
    for i, ch in enumerate(text):
        if escaped:
            escaped = False
        elif quote and ch == "\\":
            escaped = True
        elif ch == quote:
            quote = None
        elif ch in ("'", '"'):
            quote = ch
        elif ch == "," and quote is None:
            items.append(text[start:i].strip())
            start = i + 1
    if quote or escaped:
        raise ValueError("unclosed quoted sparse value")
    items.append(text[start:].strip())
    return items


def parse_row(line: str, source_columns: Sequence[dict[str, Any]]) -> list[Cell]:
    """Return cells in source order; ignored columns are filtered by caller."""
    text = line.strip()
    if text.startswith("{"):
        if not text.endswith("}"):
            raise ValueError("unclosed sparse row")
        cells: list[Cell | None] = []
        for col in source_columns:
            typ = col["type"]
            if typ == "numeric":
                cells.append(Cell("0"))
            elif typ == "nominal" and col.get("nominal_values"):
                cells.append(Cell(col["nominal_values"][0]))
            else:
                cells.append(None)
        items = _split_sparse_items(text[1:-1]) if text[1:-1].strip() else []
        seen: set[int] = set()
        for item in items:
            pieces = item.split(maxsplit=1)
            if len(pieces) != 2 or not pieces[0].isdigit():
                raise ValueError("invalid sparse index/value")
            idx = int(pieces[0])
            if idx >= len(cells) or idx in seen:
                raise ValueError("duplicate or out-of-range sparse index")
            seen.add(idx)
            token = _split_fields(pieces[1])
            if len(token) != 1:
                raise ValueError("invalid sparse value")
            cells[idx] = token[0]
        if any(cell is None for cell in cells):
            raise ValueError("sparse default lacks verified nominal/string value")
        return [cell for cell in cells if cell is not None]
    cells = _split_fields(text)
    if len(cells) != len(source_columns):
        raise ValueError(f"row field count {len(cells)} != schema field count {len(source_columns)}")
    return cells
