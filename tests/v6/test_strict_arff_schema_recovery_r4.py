"""Path-C R4 admission and digest-custody tests from frozen evidence."""

from hashlib import sha256
import json
from pathlib import Path

import pytest

from backend.automl.v6.canonical import CanonicalizationError
from scripts.successor_preparation import strict_arff_schema_recovery_r4 as r4


ROOT = Path(__file__).resolve().parents[2]
REVIEWS = ROOT / "backend/outputs/successor_preparation/successor_pre2/reviews"
HR2 = REVIEWS / "arff_schema_recovery_remediation2_hr2"
HR3 = REVIEWS / "arff_schema_recovery_remediation3_hr3"
RAW = REVIEWS / "prospective_source_baseline_pilot1/raw"


def _json(folder, name):
    return json.loads((folder / name).read_text())


SIX = _json(HR3, "deterministic_adversarial_test_results.json")["minimal_counterexamples"]
EIGHT = [x for x in _json(HR3, "quoted_name_and_escape_conformance.json")["fixtures"]
         if x["verdict"] == "UNRESOLVED"]
HR1 = _json(HR2, "hr1_original_failure_reproduction.json")["fixtures"]
HR2_FALSE = [x for x in (
    _json(HR2, "independent_header_grammar_matrix.json")["fixtures"] +
    _json(HR2, "adversarial_mutation_test_results.json")["fixtures"])
    if x.get("false_acceptance") or (x.get("expected") == "INVALID" and x.get("match") is False)]
VALID = [x for x in _json(HR2, "independent_header_grammar_matrix.json")["fixtures"]
         if x["expected"] == "VALID"]


@pytest.mark.parametrize("case", SIX, ids=lambda x: x["fixture_id"])
def test_exact_hr3_nominal_controls_are_unresolved_without_digest(case):
    raw = bytes.fromhex(case["raw_hex"])
    assert sha256(raw).hexdigest() == case["input_sha256"]
    with pytest.raises(r4.HeaderError) as raised:
        r4.parse_arff_header(raw)
    assert (raised.value.admission_status, raised.value.byte_offset) == (
        r4.UNRESOLVED_TOKENIZATION, case["expected_error_offset"])
    assert r4.assess_arff_header(raw)["canonical_schema_sha256"] is None


@pytest.mark.parametrize("case", EIGHT, ids=lambda x: x["fixture_id"])
def test_exact_unresolved_quote_cases_have_explicit_status(case):
    raw = bytes.fromhex(case["raw_hex"])
    assert sha256(raw).hexdigest() == case["input_sha256"]
    with pytest.raises(r4.HeaderError) as raised:
        r4.validate_arff_header(raw)
    assert raised.value.admission_status == r4.UNRESOLVED_QUOTATION_SEMANTICS
    decision = r4.assess_arff_header(raw)
    assert decision["admission_status"] == r4.UNRESOLVED_QUOTATION_SEMANTICS
    assert decision["canonical_schema_sha256"] is None


@pytest.mark.parametrize("case", HR1, ids=lambda x: x["id"])
def test_hr1_exact_regressions_remain_rejected(case):
    raw = bytes.fromhex(case["raw_input_hex"])
    assert sha256(raw).hexdigest() == case["raw_sha256"]
    with pytest.raises(r4.HeaderError) as raised:
        r4.parse_arff_header(raw)
    assert (raised.value.code, raised.value.byte_offset) == (
        case["r2_error"]["code"], case["r2_error"]["zero_based_offset"])


@pytest.mark.parametrize("case", HR2_FALSE, ids=lambda x: x["id"])
def test_hr2_exact_regressions_remain_rejected(case):
    raw = bytes.fromhex(case["raw_hex"])
    assert sha256(raw).hexdigest() == case["raw_sha256"]
    with pytest.raises(r4.HeaderError) as raised:
        r4.parse_arff_header(raw)
    assert raised.value.admission_status == r4.INVALID_ARFF_SYNTAX
    assert raised.value.byte_offset == (10 if "relation" in case["id"] else 26)


@pytest.mark.parametrize("case", VALID, ids=lambda x: x["id"])
def test_predeclared_valid_schema_semantics_preserved(case):
    raw = bytes.fromhex(case["raw_hex"])
    assert sha256(raw).hexdigest() == case["raw_sha256"]
    result = r4.parse_arff_header(raw)
    assert result["admission_status"] == r4.VALIDATED_SCHEMA
    assert result["columns"] == case["expected_canonical_columns"]
    assert result["canonical_schema_sha256"] == case["expected_canonical_digest"]


@pytest.mark.parametrize("control", [0x00, 0x01, 0x0B, 0x0C, 0x1B, 0x1F])
@pytest.mark.parametrize("position", ["begin", "interior", "end", "after_comma", "before_close"])
def test_disputed_unquoted_nominal_control_contexts_are_unresolved(control, position):
    token = bytes([control])
    parts = {
        "begin": token + b"a,b", "interior": b"a" + token + b"b,c",
        "end": b"a" + token + b",b", "after_comma": b"a," + token + b"b",
        "before_close": b"a,b" + token,
    }
    raw = b"@relation f\n@attribute x {" + parts[position] + b"}\n@data\n"
    with pytest.raises(r4.HeaderError) as raised:
        r4.parse_arff_header(raw)
    assert raised.value.admission_status == r4.UNRESOLVED_TOKENIZATION
    assert raised.value.byte_offset == raw.index(token)


@pytest.mark.parametrize("token", [b"a b", b"a\tb"])
def test_embedded_unquoted_whitespace_is_unresolved(token):
    raw = b"@relation f\n@attribute x {" + token + b",c}\n@data\n"
    assert r4.assess_arff_header(raw)["admission_status"] == r4.UNRESOLVED_TOKENIZATION


@pytest.mark.parametrize("separator", [b" ", b"\t"])
def test_nominal_formatting_whitespace_remains_valid(separator):
    raw = b"@relation f\n@attribute x {a," + separator + b"b" + separator + b"}\n@data\n"
    result = r4.parse_arff_header(raw)
    assert result["source_columns"][0]["nominal_values"] == ["a", "b"]


def test_quoted_nominal_whitespace_preserves_content():
    raw = b"@relation f\n@attribute x {' a ','b,c'}\n@data\n"
    result = r4.parse_arff_header(raw)
    assert result["columns"][0]["nominal_values"] == [" a ", "b,c"]


@pytest.mark.parametrize("raw,expected", [
    (b"@relation f\n@attribute x numeric\n@data\n", r4.VALIDATED_SCHEMA),
    (b"@relation f\n@attribute x numeric\n", r4.INVALID_ARFF_SYNTAX),
    (b"@relation f\n@attribute x {a\x0bb}\n@data\n", r4.UNRESOLVED_TOKENIZATION),
    (b"@relation 'a\\q'\n@attribute x numeric\n@data\n", r4.UNRESOLVED_QUOTATION_SEMANTICS),
    (b"@relation f\n@attribute x unsupported\n@data\n", r4.UNSUPPORTED_GRAMMAR),
    (b"@relation f\n@attribute \xffx numeric\n@data\n", r4.SOURCE_ENCODING_ERROR),
])
def test_all_admission_states_are_distinguishable(raw, expected):
    decision = r4.assess_arff_header(raw)
    assert decision["admission_status"] == expected
    assert bool(decision["canonical_schema_sha256"]) == (expected == r4.VALIDATED_SCHEMA)


def test_call_order_cannot_reuse_stale_digest():
    valid = b"@relation f\n@attribute x numeric\n@data\n"
    invalid = b"@relation f\n@attribute x numeric\n"
    unresolved = b"@relation f\n@attribute x {a\x0bb}\n@data\n"
    expected = [r4.INVALID_ARFF_SYNTAX, r4.VALIDATED_SCHEMA,
                r4.UNRESOLVED_TOKENIZATION, r4.VALIDATED_SCHEMA,
                r4.UNRESOLVED_TOKENIZATION, r4.UNRESOLVED_TOKENIZATION]
    observed = [r4.assess_arff_header(raw) for raw in
                (invalid, valid, unresolved, valid, unresolved, unresolved)]
    assert [x["admission_status"] for x in observed] == expected
    assert all(x["canonical_schema_sha256"] is None for x in observed if x["admission_status"] != r4.VALIDATED_SCHEMA)
    assert observed[1]["canonical_schema_sha256"] == observed[3]["canonical_schema_sha256"]


def test_serialization_error_stays_non_authoritative(monkeypatch):
    def broken(_columns):
        raise CanonicalizationError("synthetic serialization failure")
    monkeypatch.setattr(r4, "canonical_digest", broken)
    raw = b"@relation f\n@attribute x numeric\n@data\n"
    decision = r4.assess_arff_header(raw)
    assert decision["admission_status"] == r4.UNSUPPORTED_GRAMMAR
    assert decision["canonical_schema_sha256"] is None


def test_did40723_and_47199_retained_headers():
    bad = (RAW / "40723.bin").read_bytes()
    good = (RAW / "47199.bin").read_bytes()
    assert sha256(bad).hexdigest() == "fe27d506c763249c986219f9485f84762187cb68a425a3a0a4d336be50a61fd0"
    assert sha256(good).hexdigest() == "256b04e0493d1c950ea9e5857e8789b29b504e402591a3bc95204b2eab562065"
    with pytest.raises(r4.HeaderError) as raised:
        r4.parse_arff_header(bad)
    assert (raised.value.admission_status, raised.value.code, raised.value.byte_offset) == (
        r4.INVALID_ARFF_SYNTAX, "UNTERMINATED_QUOTED_VALUE", 113)
    assert r4.parse_arff_header(good)["canonical_schema_sha256"] == (
        "0bfa832cd415118a307bcd989396594374c6cccb3b2f669b387e8c06c41597eb")
