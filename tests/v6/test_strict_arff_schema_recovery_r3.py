"""Specification-derived R3 lexical and digest-custody regression fixtures.

Expected classifications come from the Weka name rule and the frozen R2 schema
shape; no R3 tokenizer/helper is used to construct expected results.
"""

from hashlib import sha256
import json
from pathlib import Path

import pytest

from backend.automl.v6.canonical import canonical_digest
from scripts.successor_preparation.strict_arff_schema_recovery_r3 import (
    HeaderError, parse_arff_header, validate_arff_header,
)


ROOT = Path(__file__).resolve().parents[2]
HR2 = ROOT / "backend/outputs/successor_preparation/successor_pre2/reviews/arff_schema_recovery_remediation2_hr2"
RAW = ROOT / "backend/outputs/successor_preparation/successor_pre2/reviews/prospective_source_baseline_pilot1/raw"


def _hr2_failures():
    oracle = json.loads((HR2 / "independent_header_grammar_matrix.json").read_text())["fixtures"]
    mutations = json.loads((HR2 / "adversarial_mutation_test_results.json").read_text())["fixtures"]
    fixtures = [x for x in oracle + mutations if x.get("false_acceptance") or
                (x.get("expected") == "INVALID" and x.get("match") is False)]
    assert len(fixtures) == len({x["raw_sha256"] for x in fixtures}) == 16
    return fixtures


@pytest.mark.parametrize("fixture", _hr2_failures(), ids=lambda x: x["id"])
def test_exact_hr2_false_acceptances_fail_closed(fixture):
    raw = bytes.fromhex(fixture["raw_hex"])
    assert sha256(raw).hexdigest() == fixture["raw_sha256"]
    expected_offset = 10 if "relation" in fixture["id"] else 26
    with pytest.raises(HeaderError) as raised:
        parse_arff_header(raw)
    assert raised.value.status == "INVALID"
    assert raised.value.byte_offset == expected_offset
    assert raised.value.code.endswith("_NAME_INITIAL")


@pytest.mark.parametrize("fixture", json.loads((HR2 / "hr1_original_failure_reproduction.json").read_text())["fixtures"],
                         ids=lambda x: x["id"])
def test_exact_hr1_false_acceptances_remain_rejected(fixture):
    raw = bytes.fromhex(fixture["raw_input_hex"])
    assert sha256(raw).hexdigest() == fixture["raw_sha256"]
    with pytest.raises(HeaderError) as raised:
        parse_arff_header(raw)
    assert (raised.value.code, raised.value.byte_offset) == (
        fixture["r2_error"]["code"], fixture["r2_error"]["zero_based_offset"])


@pytest.mark.parametrize("kind", ["relation", "attribute"])
@pytest.mark.parametrize("initial", range(0x21))
def test_documented_low_initial_range_in_context(kind, initial):
    lead = bytes([initial])
    if kind == "relation":
        raw = b"@relation " + lead + b"name\n@attribute x numeric\n@data\n"
        name_offset = 10
    else:
        raw = b"@relation good\n@attribute " + lead + b"name numeric\n@data\n"
        name_offset = 26
    if initial in (0x09, 0x20):
        # These bytes are the documented declaration separators, not name data.
        assert parse_arff_header(raw)["validation_status"] == "VALIDATED_ARFF_SCHEMA"
    elif initial in (0x0A, 0x0D):
        # A physical line ending cannot become an initial name character.
        with pytest.raises(HeaderError):
            parse_arff_header(raw)
    else:
        with pytest.raises(HeaderError) as raised:
            parse_arff_header(raw)
        assert (raised.value.status, raised.value.byte_offset) == ("INVALID", name_offset)
        assert raised.value.code.endswith("_NAME_INITIAL")


@pytest.mark.parametrize("kind", ["relation", "attribute"])
@pytest.mark.parametrize("initial", b"{},%")
def test_reserved_initials_have_no_authoritative_digest(kind, initial):
    prefix = b"@relation " if kind == "relation" else b"@relation f\n@attribute "
    suffix = (b"\n@attribute x numeric\n@data\n" if kind == "relation"
              else b" numeric\n@data\n")
    with pytest.raises(HeaderError):
        parse_arff_header(prefix + bytes([initial]) + b"name" + suffix)


@pytest.mark.parametrize("kind", ["relation", "attribute"])
def test_bang_boundary_and_non_ascii_names(kind):
    for name in (b"!name", "café".encode("utf-8")):
        raw = (b"@relation " + name + b"\n@attribute x numeric\n@data\n" if kind == "relation"
               else b"@relation f\n@attribute " + name + b" numeric\n@data\n")
        result = parse_arff_header(raw)
        assert result["validation_status"] == "VALIDATED_ARFF_SCHEMA"
        assert (result["relation_name"] if kind == "relation" else result["source_columns"][0]["name"]) == name.decode()


@pytest.mark.parametrize("kind", ["relation", "attribute"])
@pytest.mark.parametrize("name,expected", [
    (b"'two words'", "two words"), (b'"two words"', "two words"),
    (b"'a\\'b'", "a'b"), (b'"a\\"b"', 'a"b'),
])
def test_supported_quoted_names_preserve_semantics(kind, name, expected):
    raw = (b"@relation " + name + b"\n@attribute x numeric\n@data\n" if kind == "relation"
           else b"@relation f\n@attribute " + name + b" numeric\n@data\n")
    result = parse_arff_header(raw)
    assert (result["relation_name"] if kind == "relation" else result["source_columns"][0]["name"]) == expected


@pytest.mark.parametrize("kind", ["relation", "attribute"])
@pytest.mark.parametrize("control", [0x00, 0x01, 0x0B, 0x1B, 0x1F])
def test_control_inside_unquoted_name_is_unresolved_without_digest(kind, control):
    raw = (b"@relation a" + bytes([control]) + b"b\n@attribute x numeric\n@data\n" if kind == "relation"
           else b"@relation f\n@attribute a" + bytes([control]) + b"b numeric\n@data\n")
    with pytest.raises(HeaderError) as raised:
        parse_arff_header(raw)
    assert raised.value.status == "AMBIGUOUS"
    assert raised.value.byte_offset == raw.index(bytes([control]))


@pytest.mark.parametrize("kind", ["relation", "attribute"])
def test_control_inside_quoted_name_is_unresolved_without_digest(kind):
    raw = (b"@relation 'a\x01b'\n@attribute x numeric\n@data\n" if kind == "relation"
           else b"@relation f\n@attribute 'a\x01b' numeric\n@data\n")
    with pytest.raises(HeaderError) as raised:
        parse_arff_header(raw)
    assert raised.value.status == "AMBIGUOUS"
    assert raised.value.byte_offset == raw.index(b"\x01")


def test_full_valid_schema_structure_and_digest_are_preserved():
    raw = (b"@relation 'two words'\r\n@attribute z {'b,c',' a '}\r\n"
           b"@attribute a REAL\r\n@attribute date DATE \"yyyy-MM-dd HH:mm:ss\"\r\n@data\r\n")
    expected = [
        {"name": "a", "type": "numeric", "nominal_values": None, "occurrence": 0},
        {"name": "date", "type": "date", "nominal_values": None, "occurrence": 0},
        {"name": "z", "type": "nominal", "nominal_values": [" a ", "b,c"], "occurrence": 0},
    ]
    result = parse_arff_header(raw)
    assert result["relation_name"] == "two words"
    assert result["columns"] == expected
    assert result["canonical_schema_sha256"] == canonical_digest(expected)
    assert [x["name"] for x in result["source_columns"]] == ["z", "a", "date"]
    assert result["header_end_offset"] == len(raw)


@pytest.mark.parametrize("raw", [
    b"@relation \x01bad\n@attribute x numeric\n@data\n",
    b"@relation f\n@attribute x numeric\n@attribute \x01bad numeric\n@data\n",
    b"@relation f\n@attribute x numeric\n@data extra\n",
    b"@relation f\n@attribute x numeric\n",
    b"@relation 'unfinished\n@attribute x numeric\n@data\n",
    b"@relation f\n@attribute x numeric\n@unknown a\n@data\n",
    b"@relation f\n@attribute x numeric\n@attribute y \xff\n@data\n",
])
def test_partial_or_invalid_header_never_returns_digest(raw):
    with pytest.raises(HeaderError):
        validate_arff_header(raw)
    with pytest.raises(HeaderError):
        parse_arff_header(raw)


def test_repeated_calls_do_not_reuse_digest():
    good = b"@relation f\n@attribute x numeric\n@data\n"
    bad = b"@relation f\n@attribute \x01x numeric\n@data\n"
    digest = parse_arff_header(good)["canonical_schema_sha256"]
    for raw in (good, bad, good, bad, bad, good):
        if raw == good:
            assert parse_arff_header(raw)["canonical_schema_sha256"] == digest
        else:
            with pytest.raises(HeaderError):
                parse_arff_header(raw)


@pytest.mark.parametrize("raw,bad_byte", [
    (b"@relation caf\xc3\xa9\n@attribute x\x01y numeric\n@data\n", b"\x01"),
    (b"@relation caf\xc3\xa9\r\n@attribute \xffx numeric\r\n@data\r\n", b"\xff"),
    (b"@relation f\n@attribute 'a\\'\xff' numeric\n@data\n", b"\xff"),
    (b"@relation f\r\n@attribute \x1fx numeric\r\n@data\r\n", b"\x1f"),
])
def test_original_utf8_byte_offsets_after_multibyte_and_crlf(raw, bad_byte):
    with pytest.raises(HeaderError) as raised:
        parse_arff_header(raw)
    assert raised.value.byte_offset == raw.index(bad_byte)


def test_did40723_and_47199_retained_raw_headers():
    bad = (RAW / "40723.bin").read_bytes()
    good = (RAW / "47199.bin").read_bytes()
    assert sha256(bad).hexdigest() == "fe27d506c763249c986219f9485f84762187cb68a425a3a0a4d336be50a61fd0"
    assert sha256(good).hexdigest() == "256b04e0493d1c950ea9e5857e8789b29b504e402591a3bc95204b2eab562065"
    with pytest.raises(HeaderError) as raised:
        parse_arff_header(bad)
    assert (raised.value.code, raised.value.byte_offset) == ("UNTERMINATED_QUOTED_VALUE", 113)
    assert parse_arff_header(good)["canonical_schema_sha256"] == "0bfa832cd415118a307bcd989396594374c6cccb3b2f669b387e8c06c41597eb"
