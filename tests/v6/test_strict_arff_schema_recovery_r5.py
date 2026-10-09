"""R5 producer checks against the fixture corpus frozen before implementation."""

import hashlib
import json
from pathlib import Path

import pytest

from scripts.successor_preparation import strict_arff_schema_recovery_r5 as r5


ROOT = Path(__file__).resolve().parents[2]
REVIEWS = ROOT / "backend/outputs/successor_preparation/successor_pre2/reviews"
CORPUS_PATH = REVIEWS / "arff_schema_recovery_remediation5/independent_fixture_corpus_manifest.json"
CORPUS = json.loads(CORPUS_PATH.read_text())["fixtures"]


@pytest.mark.parametrize("case", CORPUS, ids=lambda case: case["fixture_id"])
def test_predeclared_fixture_admission_and_digest_custody(case):
    raw = bytes.fromhex(case["raw_hex"])
    assert hashlib.sha256(raw).hexdigest() == case["raw_sha256"]
    decision = r5.assess_arff_header(raw)
    assert decision["admission_status"] == case["expected_admission_status"]
    assert bool(decision["canonical_schema_sha256"]) == case["expected_authoritative_digest_present"]
    if case["expected_disputed_byte_offset"] is not None:
        assert decision["byte_offset"] == case["expected_disputed_byte_offset"]
    if case["expected_canonical_schema_sha256"] is not None:
        assert decision["canonical_schema_sha256"] == case["expected_canonical_schema_sha256"]


@pytest.mark.parametrize("case", [x for x in CORPUS if x["fixture_id"].startswith("HR4:quoted")],
                         ids=lambda case: case["fixture_id"])
def test_hr4_nominal_candidate_keeps_original_byte_evidence(case):
    raw = bytes.fromhex(case["raw_hex"])
    decision = r5.assess_arff_header(raw)
    candidate = decision["nominal_candidate"]
    assert decision["admission_status"] == r5.UNRESOLVED_QUOTATION_SEMANTICS
    assert decision["canonical_schema_sha256"] is None
    assert candidate["quoted"] is True
    assert candidate["quote_delimiter"] == "'"
    assert candidate["scientific_admission_status"] == r5.UNRESOLVED_QUOTATION_SEMANTICS
    assert candidate["diagnostic_reason_code"] == "UNRESOLVED_QUOTED_NOMINAL_CONTROL"
    assert raw[candidate["raw_start_offset"]:candidate["raw_end_offset"]].hex() == candidate["raw_hex"]
    assert decision["byte_offset"] in candidate["semantic_byte_positions"]


def test_admitted_nominal_candidates_have_common_evidence():
    raw = b"@relation f\n@attribute x {'a b','c\\'d',z}\n@data\n"
    validated = r5.validate_arff_header(raw)
    assert len(validated.nominal_candidates) == 3
    assert [x.decoded_value for x in validated.nominal_candidates] == ["a b", "c'd", "z"]
    assert [x.quoted for x in validated.nominal_candidates] == [True, True, False]
    assert all(x.scientific_admission_status == r5.VALIDATED_SCHEMA for x in validated.nominal_candidates)
    assert len(validated.nominal_candidates[1].escape_byte_positions) == 1
    result = r5.parse_arff_header(raw)
    assert result["admission_status"] == r5.VALIDATED_SCHEMA
    assert result["columns"][0]["nominal_values"] == ["a b", "c'd", "z"]


def test_repeated_cr_is_unresolved_without_normalization():
    raw = b"@relation f\r\r\n@attribute x numeric\n@data\n"
    decision = r5.assess_arff_header(raw)
    assert decision["admission_status"] == r5.UNSUPPORTED_GRAMMAR
    assert decision["error_code"] == "UNRESOLVED_PHYSICAL_LINE_CR"
    assert decision["byte_offset"] == raw.index(b"\r")
    assert decision["canonical_schema_sha256"] is None


def test_later_nominal_failure_blocks_entire_schema(monkeypatch):
    raw = b"@relation f\n@attribute x numeric\n@attribute y {a,b}\n@attribute z {'a\x00b',c}\n@data\n"
    called = []
    original = r5.canonical_digest

    def recording(columns):
        called.append(columns)
        return original(columns)

    monkeypatch.setattr(r5, "canonical_digest", recording)
    decision = r5.assess_arff_header(raw)
    assert decision["admission_status"] == r5.UNRESOLVED_QUOTATION_SEMANTICS
    assert decision["canonical_schema_sha256"] is None
    assert called == []


def test_success_failure_retry_has_no_stale_digest():
    valid = b"@relation f\n@attribute x numeric\n@data\n"
    unresolved = b"@relation f\n@attribute x {'a\x00b',c}\n@data\n"
    invalid = b"@relation f\n@attribute x numeric\n"
    sequence = [valid, unresolved, valid, invalid, valid, unresolved, unresolved]
    results = [r5.assess_arff_header(raw) for raw in sequence]
    assert [r["admission_status"] for r in results] == [
        r5.VALIDATED_SCHEMA, r5.UNRESOLVED_QUOTATION_SEMANTICS,
        r5.VALIDATED_SCHEMA, r5.INVALID_ARFF_SYNTAX,
        r5.VALIDATED_SCHEMA, r5.UNRESOLVED_QUOTATION_SEMANTICS,
        r5.UNRESOLVED_QUOTATION_SEMANTICS]
    assert len({r["canonical_schema_sha256"] for r in results if r["admission_status"] == r5.VALIDATED_SCHEMA}) == 1
    assert all(r["canonical_schema_sha256"] is None for r in results if r["admission_status"] != r5.VALIDATED_SCHEMA)


def test_invalid_utf8_offset_after_nominal_formatting():
    raw = b"@relation f\n@attribute x {  \xff,b}\n@data\n"
    decision = r5.assess_arff_header(raw)
    assert decision["admission_status"] == r5.SOURCE_ENCODING_ERROR
    assert decision["byte_offset"] == raw.index(b"\xff")
    assert decision["canonical_schema_sha256"] is None
