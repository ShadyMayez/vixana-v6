"""Independent byte fixtures for isolated ARFF schema recovery."""

from pathlib import Path
import hashlib

import pytest

from backend.automl.v6.canonical import canonical_digest
from scripts.successor_preparation.strict_arff_schema_recovery_r1 import HeaderError, parse_arff_header


def document(declaration: bytes, ending: bytes = b"\n") -> bytes:
    return b"@relation fixture" + ending + declaration + ending + b"@data" + ending + b"secret,row,is,never,parsed\n"


@pytest.mark.parametrize("declaration,expected", [
    (b"@attribute x {alpha,beta}", ["alpha", "beta"]),
    (b"@attribute x {'alpha beta',gamma}", ["alpha beta", "gamma"]),
    (b"@attribute x {'alpha,beta',gamma}", ["alpha,beta", "gamma"]),
    (b"@attribute x {'a\\'b',gamma}", ["a'b", "gamma"]),
    (b'@attribute x {"a\\"b",gamma}', ['a"b', "gamma"]),
    (b"@attribute x {'a\"b',gamma}", ['a"b', "gamma"]),
    (b"@attribute x {' leading ',plain}", [" leading ", "plain"]),
    (b"@attribute x {caf\xc3\xa9,plain}", ["café", "plain"]),
])
def test_valid_nominal_bytes_preserved(declaration, expected):
    result = parse_arff_header(document(declaration))
    assert result["columns"][0]["nominal_values"] == sorted(expected)
    assert result["canonical_schema_sha256"] == canonical_digest(result["columns"])
    assert parse_arff_header(document(declaration)) == result


@pytest.mark.parametrize("declaration,code,status", [
    (b'@attribute x {"broken,good}', "UNTERMINATED_QUOTED_VALUE", "INVALID"),
    (b"@attribute x {'broken,good}", "UNTERMINATED_QUOTED_VALUE", "INVALID"),
    (b"@attribute x {a,b", "UNMATCHED_NOMINAL_BRACE", "INVALID"),
    (b"@attribute x {a,,b}", "EMPTY_NOMINAL_ENTRY", "INVALID"),
    (b"@attribute x {a,}", "EMPTY_NOMINAL_ENTRY", "INVALID"),
    (b"@attribute x {'a,b}", "UNTERMINATED_QUOTED_VALUE", "INVALID"),
    (b'@attribute x {a"b,c}', "AMBIGUOUS_UNQUOTED_NOMINAL", "AMBIGUOUS"),
    (b"@attribute x {'a\\qb',c}", "UNSUPPORTED_ESCAPE", "AMBIGUOUS"),
    (b"@attribute x {'a'b,c}", "EXPECTED_NOMINAL_DELIMITER", "INVALID"),
    (b"@attribute x {a b,c}", "UNQUOTED_NOMINAL_WHITESPACE", "INVALID"),
])
def test_malformed_or_ambiguous_fails_closed(declaration, code, status):
    with pytest.raises(HeaderError) as raised:
        parse_arff_header(document(declaration))
    assert raised.value.code == code
    assert raised.value.status == status
    assert raised.value.byte_offset >= len(b"@relation fixture\n")
    with pytest.raises(HeaderError) as repeated:
        parse_arff_header(document(declaration))
    assert repeated.value == raised.value


def test_crlf_utf8_and_attribute_name():
    result = parse_arff_header(document(b"@attribute 'na\xc3\xafve name' {caf\xc3\xa9,tea}", b"\r\n"))
    assert result["columns"][0]["name"] == "naïve name"
    assert result["columns"][0]["nominal_values"] == ["café", "tea"]


def test_did40723_retained_header_rejected_without_historical_mutation():
    root = Path(__file__).resolve().parents[2]
    raw = root / "backend/outputs/successor_preparation/successor_pre2/reviews/prospective_source_baseline_pilot1/raw/40723.bin"
    historical = root / "backend/outputs/successor_preparation/successor_pre2/successor_schema_recovery_subordinate_r6.json"
    before = hashlib.sha256(historical.read_bytes()).hexdigest()
    assert hashlib.sha256(raw.read_bytes()).hexdigest() == "fe27d506c763249c986219f9485f84762187cb68a425a3a0a4d336be50a61fd0"
    with pytest.raises(HeaderError) as raised:
        parse_arff_header(raw.read_bytes())
    assert (raised.value.status, raised.value.code, raised.value.byte_offset) == (
        "INVALID", "UNTERMINATED_QUOTED_VALUE", 113)
    assert hashlib.sha256(historical.read_bytes()).hexdigest() == before


def test_unaffected_recovered_control_matches_accepted_schema():
    root = Path(__file__).resolve().parents[2]
    raw = root / "backend/outputs/successor_preparation/successor_pre2/reviews/prospective_source_baseline_pilot1/raw/47199.bin"
    assert parse_arff_header(raw.read_bytes())["canonical_schema_sha256"] == (
        "0bfa832cd415118a307bcd989396594374c6cccb3b2f669b387e8c06c41597eb")


def test_data_rows_are_not_inspected():
    first = document(b"@attribute x {a,b}")
    second = first.replace(b"secret,row,is,never,parsed", b"anything,else,can,be,here")
    assert parse_arff_header(first) == parse_arff_header(second)
