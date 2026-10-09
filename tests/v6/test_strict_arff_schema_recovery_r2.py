"""Byte-exact independent expectations for the isolated R2 header validator."""

from hashlib import sha256
from pathlib import Path

import pytest

from backend.automl.v6.canonical import canonical_digest
from scripts.successor_preparation.strict_arff_schema_recovery_r2 import (
    HeaderError, parse_arff_header, validate_arff_header,
)


HR1_FAILURES = {
    "unterminated_relation": (b'@relation "broken\n@attribute x {a,b}\n@data\n',
                              "71aef1f589e66b8f45a182bfd71541c30f926e16385063cefcd83f6c81911e8d",
                              "UNTERMINATED_QUOTED_VALUE", 10),
    "unquoted_relation_space": (b'@relation two words\n@attribute x {a,b}\n@data\n',
                                "03ea47d5f1bfd1971ceabc5a33a1ad9433859ccb72587280ec638c7cdf5bedd6",
                                "TRAILING_RELATION_BYTES", 13),
    "missing_relation": (b'@attribute x {a,b}\n@data\n',
                         "a4d338a246ad20d6dcb51771f2b01fb2a4239b5a146ea5af1cde70ab795f8fe5",
                         "MISSING_RELATION_BEFORE_ATTRIBUTE", 0),
    "duplicate_relation": (b'@relation one\n@relation two\n@attribute x {a,b}\n@data\n',
                           "8156c7bd146cd007bf074c95d8282811b625b0f476e91bdb1e59123e94ce52c5",
                           "DUPLICATE_OR_LATE_RELATION", 14),
}


@pytest.mark.parametrize("name", list(HR1_FAILURES))
def test_all_exact_hr1_false_acceptances_now_reject(name):
    raw, saved_sha, code, offset = HR1_FAILURES[name]
    assert sha256(raw).hexdigest() == saved_sha
    for _ in range(2):
        with pytest.raises(HeaderError) as raised:
            parse_arff_header(raw)
        assert (raised.value.status, raised.value.code, raised.value.byte_offset) == (
            "INVALID", code, offset)


@pytest.mark.parametrize("relation,expected_name", [
    (b"plain", "plain"),
    (b"'two words'", "two words"),
    (b'"two words"', "two words"),
    (b"'a\\'b'", "a'b"),
    ("café".encode(), "café"),
])
def test_valid_relation_forms_preserve_name(relation, expected_name):
    raw = b"% leading comment\n@relation " + relation + b" % trailing comment\n@attribute x {a,b}\n@data\n"
    result = parse_arff_header(raw)
    assert result["validation_status"] == "VALIDATED_ARFF_SCHEMA"
    assert result["relation_name"] == expected_name
    assert result["columns"][0]["nominal_values"] == ["a", "b"]


@pytest.mark.parametrize("relation", [
    b'"unfinished', b"'unfinished", b"two words", b"plain extra", b"'ok'junk",
    b"'a\\q'", b"''",
])
def test_bad_or_ambiguous_relation_never_gets_digest(relation):
    raw = b"@relation " + relation + b"\n@attribute x numeric\n@data\n"
    with pytest.raises(HeaderError):
        parse_arff_header(raw)


@pytest.mark.parametrize("raw", [
    b"@relation a\n@relation b\n@attribute x numeric\n@data\n",
    b"@attribute x numeric\n@relation a\n@data\n",
    b"@relation a\n@data\n",
    b"@relation a\n@attribute x numeric\n",
    b"@relation a\n@attribute x numeric\n@unknown a\n@data\n",
    b"@relation a\n@attribute x numeric\n@data extra\n",
    b"@relation a\n@attribute x {a,,b}\n@data\n",
    b"@relation a\n@attribute x {'unfinished,b}\n@data\n",
])
def test_incomplete_or_malformed_header_never_gets_digest(raw):
    with pytest.raises(HeaderError):
        parse_arff_header(raw)


def test_valid_then_invalid_then_valid_has_no_stale_digest():
    good = b"@relation first\n@attribute x {a,b}\n@data\n"
    bad = b'@relation "broken\n@attribute x {a,b}\n@data\n'
    expected = parse_arff_header(good)["canonical_schema_sha256"]
    for _ in range(3):
        with pytest.raises(HeaderError):
            parse_arff_header(bad)
    assert parse_arff_header(good)["canonical_schema_sha256"] == expected


@pytest.mark.parametrize("raw", [
    b"@relation f\n@attribute x {'\xff',b}\n@data\n",
    b"@relation f\n@attribute x {'a\\\xff',b}\n@data\n",
    b"@relation f\n@attribute x {'a\\'\xff',b}\n@data\n",
    b"@relation f\n@attribute x {'a\\'\xc3',b}\n@data\n",
    b"@relation f\r\n@attribute x {'a\\'\xff',b}\r\n@data\r\n",
    b"@relation \xff\n@attribute x numeric\n@data\n",
    b"% invalid comment \xff\n@relation f\n@attribute x numeric\n@data\n",
])
def test_invalid_utf8_reports_original_zero_based_byte(raw):
    bad = raw.index(b"\xff") if b"\xff" in raw else raw.index(b"\xc3")
    with pytest.raises(HeaderError) as raised:
        parse_arff_header(raw)
    assert (raised.value.code, raised.value.byte_offset) == ("INVALID_UTF8", bad)


def test_full_valid_schema_and_source_order_with_lf_crlf_and_comments():
    expected_columns = [
        {"name": "a", "type": "numeric", "nominal_values": None, "occurrence": 0},
        {"name": "date", "type": "date", "nominal_values": None, "occurrence": 0},
        {"name": "z", "type": "nominal", "nominal_values": [" a ", "b,c"], "occurrence": 0},
    ]
    for ending in (b"\n", b"\r\n"):
        raw = ending.join([
            b"% comment", b"@relation 'two words'", b"@attribute z {'b,c',' a '}",
            b"@attribute a REAL", b'@attribute date DATE "yyyy-MM-dd HH:mm:ss"',
            b"@data", b"{0 'b,c'}", b"",
        ])
        validated = validate_arff_header(raw)
        assert [x.name for x in validated.source_columns] == ["z", "a", "date"]
        result = parse_arff_header(raw)
        assert result["columns"] == expected_columns
        assert result["canonical_schema_sha256"] == canonical_digest(expected_columns)
        assert result["source_columns"][0]["name"] == "z"
        assert result["header_end_offset"] == raw.index(b"@data") + len(b"@data") + len(ending)
        assert parse_arff_header(raw) == result


def test_nominal_domain_order_and_meaningful_difference():
    def schema(values):
        return parse_arff_header(b"@relation f\n@attribute x {" + values + b"}\n@data\n")
    assert schema(b"b,a")["canonical_schema_sha256"] == schema(b"a,b")["canonical_schema_sha256"]
    assert schema(b"b,a")["canonical_schema_sha256"] != schema(b"b,c")["canonical_schema_sha256"]


def test_did40723_and_valid_retained_control():
    root = Path(__file__).resolve().parents[2]
    raw_dir = root / "backend/outputs/successor_preparation/successor_pre2/reviews/prospective_source_baseline_pilot1/raw"
    malformed = (raw_dir / "40723.bin").read_bytes()
    assert sha256(malformed).hexdigest() == "fe27d506c763249c986219f9485f84762187cb68a425a3a0a4d336be50a61fd0"
    with pytest.raises(HeaderError) as raised:
        parse_arff_header(malformed)
    assert (raised.value.code, raised.value.byte_offset) == ("UNTERMINATED_QUOTED_VALUE", 113)
    control = parse_arff_header((raw_dir / "47199.bin").read_bytes())
    assert control["canonical_schema_sha256"] == "0bfa832cd415118a307bcd989396594374c6cccb3b2f669b387e8c06c41597eb"


def test_rows_are_outside_header_validation():
    prefix = b"@relation f\n@attribute x numeric\n@data\n"
    assert parse_arff_header(prefix + b"0\n") == parse_arff_header(prefix + b"secret\n")


def test_directives_are_case_insensitive():
    raw = b"@RELATION f\n@ATTRIBUTE x NUMERIC\n@DaTa\n"
    assert parse_arff_header(raw)["columns"][0]["type"] == "numeric"


def test_quoted_attribute_name_and_string_type():
    raw = b"@relation f\n@attribute 'feature label' STRING\n@data\n"
    assert parse_arff_header(raw)["columns"] == [
        {"name": "feature label", "type": "string", "nominal_values": None, "occurrence": 0}]


def test_duplicate_attribute_occurrence_and_source_order():
    raw = b"@relation f\n@attribute z numeric\n@attribute z string\n@data\n"
    result = parse_arff_header(raw)
    assert [(c["name"], c["occurrence"]) for c in result["source_columns"]] == [
        ("z", 0), ("z", 1)]


def test_dense_and_sparse_bodies_share_header_schema():
    header = b"@relation f\n@attribute x numeric\n@data\n"
    assert parse_arff_header(header + b"1\n")["canonical_schema_sha256"] == (
        parse_arff_header(header + b"{0 1}\n")["canonical_schema_sha256"])
