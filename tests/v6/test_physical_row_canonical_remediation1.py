"""Frozen-contract examples for the remediation serializer and ARFF token handling."""

import hashlib

import pytest

from scripts.successor_preparation.physical_row_canonical_r1 import (
    Cell,
    exact_decimal,
    parse_row,
    serialize_cell,
)


def test_empty_and_missing_are_different() -> None:
    assert serialize_cell("x", "string", Cell("")) == b"1:x6:string5:VALUE0:"
    assert serialize_cell("x", "string", Cell(None, True)) == b"1:x6:string7:MISSING0:"


def test_quoted_marker_and_whitespace_survive_parsing() -> None:
    columns = [{"type": "string"}, {"type": "string"}, {"type": "string"}]
    row = parse_row("?, '?', ' ? '", columns)
    assert row == [Cell(None, True), Cell("?"), Cell(" ? ")]
    assert len({serialize_cell("x", "string", cell) for cell in row}) == 3


def test_long_exact_decimals_do_not_collapse() -> None:
    a = "1.00000000000000000000000000001"
    b = "1.00000000000000000000000000002"
    assert exact_decimal(a) == a
    assert exact_decimal(b) == b
    assert serialize_cell("x", "numeric", a) != serialize_cell("x", "numeric", b)


@pytest.mark.parametrize("spellings", [
    ("1", "1.0", "1e0", "+01.000"),
    ("0", "-0", "-0.000e9"),
    ("2.5", "2.50", "25e-1"),
    ("9007199254740993", "9.007199254740993e15"),
])
def test_exact_equivalent_numeric_spellings(spellings: tuple[str, ...]) -> None:
    assert len({exact_decimal(token) for token in spellings}) == 1


def test_distinct_numeric_values_and_non_finite_rejected() -> None:
    assert exact_decimal("0.10000000000000001") != exact_decimal("0.10000000000000002")
    assert exact_decimal("9007199254740992") != exact_decimal("9007199254740993")
    for token in ("NaN", "Infinity", "not-a-number"):
        with pytest.raises(ValueError):
            exact_decimal(token)


def test_unicode_lengths_are_utf8_bytes_and_nfc() -> None:
    assert serialize_cell("é", "string", Cell("e\u0301")) == "2:é6:string5:VALUE2:é".encode()


def test_nominal_vocabulary_sparse_default_and_explicit_missing() -> None:
    columns = [{"type": "nominal", "nominal_values": ["first", "second"]}, {"type": "numeric"}]
    assert parse_row("{1 2}", columns) == [Cell("first"), Cell("2")]
    assert parse_row("{0 ?,1 2}", columns) == [Cell(None, True), Cell("2")]
    with pytest.raises(ValueError, match="verified nominal"):
        parse_row("{}", [{"type": "nominal"}])


def test_csv_escaping_and_sparse_quoted_values() -> None:
    columns = [{"type": "string"}, {"type": "numeric"}]
    assert parse_row("'a,b',1", columns) == [Cell("a,b"), Cell("1")]
    assert parse_row("'D\\'Artagnan',1", columns) == [Cell("D'Artagnan"), Cell("1")]
    assert parse_row("{0 'a,b',1 2}", columns) == [Cell("a,b"), Cell("2")]


def test_ignored_and_row_identifier_columns_are_not_in_canonical_row() -> None:
    source_columns = [
        {"type": "numeric", "name": "row_id", "ignored": True},
        {"type": "string", "name": "label"},
        {"type": "string", "name": "unused", "ignored": True},
    ]
    first = parse_row("1,'A',foo", source_columns)
    second = parse_row("2,'A',bar", source_columns)
    digest = lambda row: hashlib.sha256(b"".join(
        serialize_cell(col["name"], col["type"], cell)
        for col, cell in zip(source_columns, row) if not col.get("ignored")
    )).hexdigest()
    assert digest(first) == digest(second)


def test_duplicate_row_multiplicity_is_counted() -> None:
    rows = ["1,A", "1,A", "2,B"]
    columns = [{"type": "numeric", "name": "x"}, {"type": "nominal", "name": "y"}]
    hashes = [hashlib.sha256(b"".join(
        serialize_cell(col["name"], col["type"], cell)
        for col, cell in zip(columns, parse_row(row, columns))
    )).hexdigest() for row in rows]
    assert hashes[0] == hashes[1] != hashes[2]
    assert {h: hashes.count(h) for h in set(hashes)}[hashes[0]] == 2
