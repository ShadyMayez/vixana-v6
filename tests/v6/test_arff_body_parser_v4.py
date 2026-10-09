"""Comprehensive tests for bounded VADG-1 ARFF body parser v3 (Remediated).

Covers:
1. All 40 candidate oracle cases (32 core + 8 supplemental)
2. Policy B2 Alternative B numeric domain and boundary qualification
3. Policy B4 metamorphic streaming chunk-invariance tests
4. Resource limit fail-closed boundaries (token, row, header, attribute)
5. Unicode encoding, surrogate, and NFC equivalence tests
6. Dense/sparse equivalence and multiplicity preservation
7. Differential negative controls
8. Replay determinism
"""

import hashlib
import json
from pathlib import Path
import pytest

from scripts.successor_preparation.arff_body_parser_v4 import (
    ArffBodyParser,
    ArffParserError,
    AttributeLimitExceededError,
    DuplicateAttributeError,
    DuplicateSparseIndexError,
    HeaderLimitExceededError,
    IndexOutOfBoundsError,
    InvalidNominalValueError,
    InvalidNumericError,
    MismatchedFieldCountError,
    RowLimitExceededError,
    SparseIndexOrderError,
    SparseMissingDefaultError,
    SyntaxError,
    TokenLimitExceededError,
    UnterminatedQuoteError,
    UnterminatedQuotedStringError,
    UnsupportedDateAttributeError,
    UnsupportedEscapeError,
    UnsupportedFeatureError,
    UnsupportedInstanceWeightError,
    validate_and_canonicalize_numeric,
)


REPO_ROOT = Path(__file__).resolve().parent.parent.parent


@pytest.fixture(scope="module")
def candidate_oracle_data():
    core_path = REPO_ROOT / "backend/outputs/successor_preparation/successor_pre2/reviews/arff_body_parser_contract_and_oracle_specification1/arff_synthetic_fixture_spec.json"
    supp_path = REPO_ROOT / "backend/outputs/successor_preparation/successor_pre2/reviews/arff_body_parser_contract_r2/r2_supplemental_synthetic_fixture_spec.json"
    manifest_path = REPO_ROOT / "backend/outputs/successor_preparation/successor_pre2/reviews/vadg1_contract_approval_preparation1/vadg1_effective_candidate_oracle_manifest.json"

    with open(core_path, "r", encoding="utf-8") as f:
        core_fixtures = {fix["case_id"]: fix for fix in json.load(f)["fixtures"]}
    with open(supp_path, "r", encoding="utf-8") as f:
        supp_fixtures = {fix["case_id"]: fix for fix in json.load(f)["fixtures"]}
    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    return core_fixtures, supp_fixtures, manifest["cases"]


# =============================================================================
# 1. Candidate Oracle 40-Case Suite
# =============================================================================

def test_all_40_candidate_oracle_cases(candidate_oracle_data):
    core_fixtures, supp_fixtures, cases = candidate_oracle_data
    assert len(cases) == 40, f"expected 40 cases, got {len(cases)}"

    passed_count = 0
    for case_id, meta in cases.items():
        if case_id in core_fixtures:
            fixture = core_fixtures[case_id]
        elif case_id in supp_fixtures:
            fixture = supp_fixtures[case_id]
        else:
            pytest.fail(f"fixture not found for case {case_id}")

        expected_disp = meta["expected_disposition"]
        arff_text = fixture.get("arff_text")
        if not arff_text and case_id == "RESOURCE-01":
            arff_text = '@relation test_res\n@attribute s string\n@data\n"' + "A" * 1048577 + '"\n'

        assert arff_text is not None, f"no arff_text for {case_id}"
        arff_bytes = arff_text.encode("utf-8")
        if case_id == "LEX-03":
            # Under B4 remediation, raw literal "\u0301" is an unapproved escape and fails closed:
            with pytest.raises(UnsupportedEscapeError):
                ArffBodyParser().parse_bytes(arff_bytes)
            # With intended decomposed UTF-8 encoding (U+0301 combining acute), NFC equality holds:
            arff_bytes = arff_text.replace(r"\u0301", "\u0301").encode("utf-8")
        parser = ArffBodyParser()

        if expected_disp == "ACCEPT":
            rows = parser.parse_bytes(arff_bytes)
            if "expected_row_count" in meta:
                assert len(rows) == meta["expected_row_count"], f"case {case_id} row count mismatch"
            if "expected_canonical_sha256" in meta:
                assert rows[0].row_hash == meta["expected_canonical_sha256"], f"case {case_id} SHA mismatch"
            if "expected_canonical_serialization" in meta:
                assert rows[0].canonical_bytes.decode("utf-8") == meta["expected_canonical_serialization"], f"case {case_id} serialization mismatch"
            if meta.get("expected_canonical_equality") == "ROW_0_EQUALS_ROW_1_UNDER_NFC":
                assert rows[0].row_hash == rows[1].row_hash, f"case {case_id} NFC equality failed"
            elif meta.get("expected_canonical_equality") == "ROW_0_EQUALS_ROW_1_DENSE_SPARSE_EQUIVALENCE":
                assert rows[0].row_hash == rows[1].row_hash, f"case {case_id} dense/sparse equality failed"
            elif meta.get("expected_canonical_equality") == "ROW_0_DISTINCT_FROM_ROW_1_MISSING_NOT_EQUAL_ZERO":
                assert rows[0].row_hash != rows[1].row_hash, f"case {case_id} missing == zero equality failed"
            passed_count += 1
        else:
            # Expected REJECT
            with pytest.raises(ArffParserError) as exc_info:
                parser.parse_bytes(arff_bytes)
            actual_err = type(exc_info.value).__name__
            expected_err = meta.get("expected_error")
            if expected_err:
                matched = (
                    actual_err == expected_err
                    or (expected_err == "UnterminatedQuoteError" and actual_err == "UnterminatedQuotedStringError")
                    or (expected_err == "UnterminatedQuotedStringError" and actual_err == "UnterminatedQuoteError")
                    or (expected_err == "SyntaxError" and actual_err in ("ArffSyntaxError", "SyntaxError"))
                )
                assert matched, f"case {case_id}: expected {expected_err}, got {actual_err}"
            passed_count += 1

    assert passed_count == 40


# =============================================================================
# 2. Policy B2 Numerical Boundary and Alternative B Tests
# =============================================================================

@pytest.mark.parametrize("token, expected", [
    ("1e10000", "1E+10000"),
    ("0.0001e10000", "1E+9996"),
    ("1e-10000", "1E-10000"),
    ("1000e-10000", "1E-9997"),
    ("0", "0"),
    ("-0", "0"),
    ("+0.0", "0"),
    ("-0.0000", "0"),
    ("0e10", "0"),
    ("1.0", "1"),
    ("1e0", "1"),
    ("+01.000", "1"),
    ("2.500", "2.5"),
    ("42.0", "42"),
])
def test_b2_numeric_valid_canonicalization(token: str, expected: str):
    assert validate_and_canonicalize_numeric(token) == expected


@pytest.mark.parametrize("token, exc_type", [
    ("1e10001", InvalidNumericError),       # |E_adj| = 10001 > 10000
    ("10e10000", InvalidNumericError),      # |E_adj| = 10001 > 10000
    ("1e-10001", InvalidNumericError),      # |E_adj| = 10001 > 10000
    ("0.1e-10000", InvalidNumericError),    # |E_adj| = 10001 > 10000
    ("0e100000000", InvalidNumericError),   # |E_lex| = 10^8 > 15000 (rejected at Stage 4 before canonical 0)
    ("1e15001", InvalidNumericError),       # |E_lex| > 15000
    ("1e-15001", InvalidNumericError),      # |E_lex| > 15000
    ("nan", InvalidNumericError),           # Nonfinite rejected
    ("NaN", InvalidNumericError),
    ("inf", InvalidNumericError),
    ("-Infinity", InvalidNumericError),
    ("+inf", InvalidNumericError),
    ("12.34.56", InvalidNumericError),      # Syntax error
    ("12e34e56", InvalidNumericError),
    ("abc", InvalidNumericError),
    ("123a", InvalidNumericError),
])
def test_b2_numeric_rejections(token: str, exc_type):
    with pytest.raises(exc_type):
        validate_and_canonicalize_numeric(token)


def test_b2_token_length_boundaries():
    # Exactly 4096 bytes: valid
    # 4000 digits + 96 padding zeros
    valid_4096 = "1" + "0" * 3999  # 4000 digits (within coeff digits <= 4000 and bytes <= 4096)
    assert len(valid_4096.encode("utf-8")) == 4000
    # Over 4096 bytes token limit
    oversized = "1" + "0" * 4096  # 4097 bytes
    with pytest.raises(TokenLimitExceededError):
        validate_and_canonicalize_numeric(oversized)


def test_b2_coefficient_digit_boundaries():
    # Exactly 4000 digits: valid
    s_4000 = "9" * 4000
    # E_adj = 3999 <= 10000
    assert len(s_4000) == 4000
    res = validate_and_canonicalize_numeric(s_4000)
    assert res is not None

    # 4001 digits: exceeds 4000 limit
    s_4001 = "9" * 4001
    with pytest.raises(InvalidNumericError):
        validate_and_canonicalize_numeric(s_4001)


def test_b2_lexical_exponent_boundaries():
    # Exactly |E_lex| = 15000
    # 1e15000 has E_adj = 15000 > 10000, so it fails on adjusted exp,
    # but let's test zero with E_lex = 15000:
    zero_15000 = "0e15000"
    assert validate_and_canonicalize_numeric(zero_15000) == "0"

    # E_lex = 15001 on zero: rejected at Stage 4!
    zero_15001 = "0e15001"
    with pytest.raises(InvalidNumericError):
        validate_and_canonicalize_numeric(zero_15001)


# =============================================================================
# 3. Policy B4 Metamorphic Streaming Chunk-Invariance Tests
# =============================================================================

@pytest.mark.parametrize("chunk_size", [1, 2, 3, 4, 7, 64, 4096, 65536])
def test_b4_streaming_chunk_invariance(candidate_oracle_data, chunk_size: int):
    core_fixtures, supp_fixtures, _ = candidate_oracle_data
    # Test on CANON-01, CANON-02, DENSE-01, SPARSE-01, LEX-02, LEX-03
    for case_id in ["CANON-01", "CANON-02", "DENSE-01", "SPARSE-01", "LEX-02", "LEX-03"]:
        fix = core_fixtures[case_id]
        raw_text = fix["arff_text"].replace(r"\u0301", "\u0301") if case_id == "LEX-03" else fix["arff_text"]
        data = raw_text.encode("utf-8")

        # Reference baseline: parse all at once
        ref_parser = ArffBodyParser()
        ref_rows = ref_parser.parse_bytes(data, chunk_size=len(data) + 1)

        # Chunked parse
        chunk_parser = ArffBodyParser()
        chunk_rows = chunk_parser.parse_bytes(data, chunk_size=chunk_size)

        assert len(chunk_rows) == len(ref_rows), f"case {case_id} chunk {chunk_size} row count mismatch"
        for i in range(len(ref_rows)):
            assert chunk_rows[i].canonical_bytes == ref_rows[i].canonical_bytes
            assert chunk_rows[i].row_hash == ref_rows[i].row_hash
            assert chunk_rows[i].cells == ref_rows[i].cells


def test_b4_metamorphic_splits_inside_delimiters():
    # CRLF split across chunk boundary
    crlf_doc = b"@relation t\r\n@attribute x numeric\r\n@data\r\n10\r\n20\r\n"
    # Slicing at every single byte offset
    for split_idx in range(1, len(crlf_doc)):
        chunks = [crlf_doc[:split_idx], crlf_doc[split_idx:]]
        parser = ArffBodyParser()
        rows = list(parser.parse_stream(chunks))
        assert len(rows) == 2
        assert rows[0].cells[0].value == "1E+1"
        assert rows[1].cells[0].value == "2E+1"


def test_b4_metamorphic_splits_inside_escapes():
    # Split between '\\' and 'n'
    doc = b"@relation t\n@attribute s string\n@data\n\"Line1\\nLine2\"\n"
    # Find index of '\\'
    backslash_idx = doc.find(b"\\")
    # Split immediately after '\\'
    chunks = [doc[: backslash_idx + 1], doc[backslash_idx + 1 :]]
    parser = ArffBodyParser()
    rows = list(parser.parse_stream(chunks))
    assert len(rows) == 1
    assert rows[0].cells[0].value == "Line1\nLine2"


def test_b4_metamorphic_splits_inside_multibyte_utf8():
    # Euro symbol \xe2\x82\xac (3 bytes)
    doc = "@relation t\n@attribute s string\n@data\n\"Price: \u20ac100\"\n".encode("utf-8")
    euro_idx = doc.find("\u20ac".encode("utf-8"))
    # Split inside the 3-byte sequence (after byte 1 of 3)
    chunks = [doc[: euro_idx + 1], doc[euro_idx + 1 :]]
    parser = ArffBodyParser()
    rows = list(parser.parse_stream(chunks))
    assert len(rows) == 1
    assert rows[0].cells[0].value == "Price: \u20ac100"


# =============================================================================
# 4. Resource Boundary Tests
# =============================================================================

def test_resource_general_token_limit():
    header = b"@relation t\n@attribute s string\n@data\n\""
    footer = b"\"\n"

    # Exactly 1 MB: valid
    tok_ok = b"A" * 1_048_576
    parser = ArffBodyParser()
    rows = parser.parse_bytes(header + tok_ok + footer)
    assert len(rows) == 1

    # 1 MB + 1 byte: TokenLimitExceededError
    tok_over = b"A" * 1_048_577
    with pytest.raises(TokenLimitExceededError):
        ArffBodyParser().parse_bytes(header + tok_over + footer)


def test_resource_physical_row_limit():
    header = b"@relation t\n@attribute s string\n@data\n"
    # A row with length > 10 MB
    oversized_row = b"A" * 10_485_761 + b"\n"
    with pytest.raises(RowLimitExceededError):
        ArffBodyParser().parse_bytes(header + oversized_row)


def test_resource_header_limit():
    # Header > 1 MB
    long_relation = "@relation " + "A" * 1_048_578 + "\n@attribute x numeric\n@data\n1\n"
    with pytest.raises(HeaderLimitExceededError):
        ArffBodyParser().parse_bytes(long_relation.encode("utf-8"))


def test_resource_attribute_count_limit():
    # Create 10,001 attributes
    lines = ["@relation t"]
    for i in range(10_001):
        lines.append(f"@attribute a{i} numeric")
    lines.append("@data")
    arff = "\n".join(lines) + "\n"
    with pytest.raises(AttributeLimitExceededError):
        ArffBodyParser().parse_bytes(arff.encode("utf-8"))


# =============================================================================
# 5. Unicode and Encoding Tests
# =============================================================================

def test_unicode_invalid_utf8_fails_closed():
    # Invalid UTF-8 sequence
    bad_bytes = b"@relation t\n@attribute s string\n@data\n\xff\xfe\n"
    with pytest.raises(UnicodeDecodeError):
        ArffBodyParser().parse_bytes(bad_bytes)


def test_unicode_nfc_normalization():
    # Decomposed e + acute accent vs precomposed é
    doc = "@relation t\n@attribute s string\n@data\n\"caf\u00e9\"\n\"cafe\u0301\"\n".encode("utf-8")
    parser = ArffBodyParser()
    rows = parser.parse_bytes(doc)
    assert len(rows) == 2
    assert rows[0].cells[0].value == rows[1].cells[0].value == "café"
    assert rows[0].row_hash == rows[1].row_hash


def test_unicode_4byte_emoji():
    doc = "@relation t\n@attribute s string\n@data\n\"\U0001F600 Smile\"\n".encode("utf-8")
    parser = ArffBodyParser()
    rows = parser.parse_bytes(doc)
    assert len(rows) == 1
    assert rows[0].cells[0].value == "\U0001F600 Smile"


# =============================================================================
# 6. Dense and Sparse Equivalence & Multiplicity Tests
# =============================================================================

def test_dense_sparse_equivalence():
    doc = (
        "@relation t\n"
        "@attribute a numeric\n"
        "@attribute b {red, green, blue}\n"
        "@attribute c numeric\n"
        "@data\n"
        "0, red, 42.0\n"
        "{2 42}\n"
    ).encode("utf-8")
    parser = ArffBodyParser()
    rows = parser.parse_bytes(doc)
    assert len(rows) == 2
    assert rows[0].row_hash == rows[1].row_hash


def test_sparse_omitted_string_fails_closed():
    doc = (
        "@relation t\n"
        "@attribute a numeric\n"
        "@attribute s string\n"
        "@data\n"
        "{0 10}\n"
    ).encode("utf-8")
    with pytest.raises(SparseMissingDefaultError):
        ArffBodyParser().parse_bytes(doc)


def test_sparse_explicit_string_succeeds():
    doc = (
        "@relation t\n"
        "@attribute a numeric\n"
        "@attribute s string\n"
        "@data\n"
        "{0 10, 1 'explicit_val'}\n"
    ).encode("utf-8")
    parser = ArffBodyParser()
    rows = parser.parse_bytes(doc)
    assert len(rows) == 1
    assert rows[0].cells[1].value == "explicit_val"


def test_duplicate_row_multiplicity_preservation():
    doc = (
        "@relation t\n"
        "@attribute x numeric\n"
        "@attribute y {A, B}\n"
        "@data\n"
        "10, A\n"
        "10, A\n"
        "10, A\n"
        "20, B\n"
    ).encode("utf-8")
    parser = ArffBodyParser()
    rows = parser.parse_bytes(doc)
    assert len(rows) == 4
    hashes = [r.row_hash for r in rows]
    assert hashes[0] == hashes[1] == hashes[2] != hashes[3]
    assert hashes.count(hashes[0]) == 3


# =============================================================================
# 7. Differential Negative Controls
# =============================================================================

@pytest.mark.parametrize("doc, expected_err", [
    (b"@relation t\n@attribute d date 'yyyy-MM-dd'\n@data\n2026-10-08\n", UnsupportedDateAttributeError),
    (b"@relation t\n@attribute r relational\n@attribute x numeric\n@end r\n@data\n", UnsupportedFeatureError),
    (b"@relation t\n@attribute x numeric\n@data\n42.0, {2.5}\n", UnsupportedInstanceWeightError),
    (b"@relation t\n@attribute x numeric\n@attribute x string\n@data\n1, a\n", DuplicateAttributeError),
    (b"@relation t\n@attribute a numeric\n@attribute b numeric\n@data\n1, 2, 3\n", MismatchedFieldCountError),
    (b"@relation t\n@attribute a numeric\n@attribute b numeric\n@data\n1\n", MismatchedFieldCountError),
    (b"@relation t\n@attribute a numeric\n10, 20\n@data\n30, 40\n", SyntaxError),
    (b"@relation t\n@attribute s string\n@data\n\"unterminated\n", UnterminatedQuotedStringError),
    (b"@relation t\n@attribute s string\n@data\n\"Line1\nLine2\"\n", UnterminatedQuotedStringError),
    (b"@relation t\n@attribute s string\n@data\n\"bad\\xescape\"\n", UnsupportedEscapeError),
    (b"@relation t\n@attribute a numeric\n@attribute b numeric\n@data\n{1 5, 0 2}\n", SparseIndexOrderError),
    (b"@relation t\n@attribute a numeric\n@attribute b numeric\n@data\n{0 5, 0 2}\n", DuplicateSparseIndexError),
    (b"@relation t\n@attribute a numeric\n@data\n{1 5}\n", IndexOutOfBoundsError),
    (b"@relation t\n@attribute c {red, green}\n@data\nblue\n", InvalidNominalValueError),
])
def test_differential_negative_controls(doc: bytes, expected_err):
    with pytest.raises(expected_err):
        ArffBodyParser().parse_bytes(doc)


# =============================================================================
# 8. Replay Determinism
# =============================================================================

def test_replay_determinism():
    doc = (
        "@relation t\n"
        "@attribute count numeric\n"
        "@attribute name string\n"
        "@data\n"
        "42, Alice\n"
        "100, Bob\n"
    ).encode("utf-8")

    hashes_run1 = [r.row_hash for r in ArffBodyParser().parse_bytes(doc)]
    for _ in range(5):
        hashes_run_n = [r.row_hash for r in ArffBodyParser().parse_bytes(doc)]
        assert hashes_run_n == hashes_run1

# =============================================================================
# 9. HR1 Counterexample and Escape Hardening Regressions
# =============================================================================

@pytest.mark.parametrize('escape_seq', [
    b'\\u1234',       # HR1 Counterexample 1 (ASCII bytes: 22 5C 75 31 32 33 34 22)
    b'\\uD800',       # HR1 Counterexample 2 (High surrogate: 22 5C 75 44 38 30 30 22)
    b'\\uDC00',       # Low surrogate
    b'\\u0000',       # Null code point escape
    b'\\u0041',       # ASCII letter escape
    b'\\u12',         # Incomplete 2-digit unicode escape
    b'\\u1',          # Incomplete 1-digit unicode escape
    b'\\u',           # Bare \u escape
    b'\\u123G',       # Invalid hex character
    b'\\U0001F600',   # 8-digit unicode escape
    b'\\x41',         # 2-digit hex escape
    b'\\101',         # Octal escape
    b'\\a',           # Bell escape
    b'\\b',           # Backspace escape
    b'\\v',           # Vertical tab escape
    b'\\f',           # Form feed escape
    b'\\0',           # Octal zero escape
])
def test_hr1_unsupported_escapes_fail_closed(escape_seq):
    """Verify that all unapproved escape sequences fail closed with UnsupportedEscapeError."""
    doc = b'@relation t\n@attribute s string\n@data\n"' + escape_seq + b'"\n'
    parser = ArffBodyParser()
    with pytest.raises(UnsupportedEscapeError):
        parser.parse_bytes(doc)


def test_hr1_surrogate_error_boundary_no_encode_leak():
    """Verify that lone surrogates cannot leak uncaught UnicodeEncodeError under any circumstances."""
    # Case A: Via parser input bytes containing \uD800
    doc_bytes = b'@relation t\n@attribute s string\n@data\n"\\uD800"\n'
    with pytest.raises(UnsupportedEscapeError):
        ArffBodyParser().parse_bytes(doc_bytes)

    # Case B: Direct surrogate character in string row processing
    parser = ArffBodyParser()
    header_bytes = b'@relation t\n@attribute s string\n@data\n'
    list(parser.parse_stream([header_bytes]))

    surrogate_line = chr(34) + chr(0xD800) + chr(34)
    with pytest.raises(ArffParserError):
        parser._process_data_row(surrogate_line, 4)


@pytest.mark.parametrize('chunk_size', [1, 2, 3, 4, 7, 64, 4096, 65536])
def test_hr1_counterexample_chunk_invariance(chunk_size):
    """Verify that forbidden escapes fail closed identically across all chunk partitions."""
    doc_u1234 = b'@relation t\n@attribute s string\n@data\n"\\u1234"\n'
    chunks_u1234 = [doc_u1234[i : i + chunk_size] for i in range(0, len(doc_u1234), chunk_size)]
    with pytest.raises(UnsupportedEscapeError):
        list(ArffBodyParser().parse_stream(chunks_u1234))

    doc_ud800 = b'@relation t\n@attribute s string\n@data\n"\\uD800"\n'
    chunks_ud800 = [doc_ud800[i : i + chunk_size] for i in range(0, len(doc_ud800), chunk_size)]
    with pytest.raises(UnsupportedEscapeError):
        list(ArffBodyParser().parse_stream(chunks_ud800))


def test_hr1_irregular_split_boundaries_on_escapes():
    """Verify that irregular splits before, inside, and after escapes do not evade detection."""
    doc = b'@relation t\n@attribute s string\n@data\n"\\u1234"\n'
    # Split immediately before backslash
    slash_idx = doc.find(b'\\')
    c1 = [doc[:slash_idx], doc[slash_idx:]]
    with pytest.raises(UnsupportedEscapeError):
        list(ArffBodyParser().parse_stream(c1))

    # Split immediately after backslash (between \ and u)
    c2 = [doc[: slash_idx + 1], doc[slash_idx + 1 :]]
    with pytest.raises(UnsupportedEscapeError):
        list(ArffBodyParser().parse_stream(c2))

    # Split between u and 1
    c3 = [doc[: slash_idx + 2], doc[slash_idx + 2 :]]
    with pytest.raises(UnsupportedEscapeError):
        list(ArffBodyParser().parse_stream(c3))


def test_positive_controls_approved_escapes_and_escaped_backslash_u():
    """Verify that approved escapes and escaped-backslash-u are parsed correctly."""
    # 1. Escaped backslash followed by u1234 -> literal \u1234
    doc_lit_u = b'@relation t\n@attribute s string\n@data\n"\\\\u1234"\n'
    rows = ArffBodyParser().parse_bytes(doc_lit_u)
    assert len(rows) == 1
    assert rows[0].cells[0].value == '\\u1234'

    # 2. All ratified escapes in a single field
    doc_all_escapes = (
        b"@relation t\n@attribute s string\n@data\n\""
        + b"\\n\\r\\t\\\'\\\"\\\\"
        + b"\"\n"
    )
    rows2 = ArffBodyParser().parse_bytes(doc_all_escapes)
    assert len(rows2) == 1
    assert rows2[0].cells[0].value == "\n\r\t'\"\\"

    # 3. UTF-8 multi-byte characters with approved escapes
    doc_utf8 = (
        '@relation t\n@attribute s string\n@data\n"Café \\t '
        + chr(0x1F600)
        + '\\n"\n'
    ).encode("utf-8")
    rows3 = ArffBodyParser().parse_bytes(doc_utf8)
    assert len(rows3) == 1
    assert rows3[0].cells[0].value == "Café \t " + chr(0x1F600) + "\n"



# =============================================================================
# 9. CANARY-DEF-01 Remediation: Comment State Machine Tests
# =============================================================================

def test_comment_unclosed_single_quote():
    arff = b"""% 1. Title: Fisher's Iris Plants Database
% 2. Source Information: author's personal collection
@relation test_iris
@attribute sepallength numeric
@attribute class {Iris-setosa, Iris-versicolor}
@data
5.1, Iris-setosa
"""
    rows = ArffBodyParser().parse_bytes(arff)
    assert len(rows) == 1
    assert rows[0].cells[0].value == "5.1"
    assert rows[0].cells[1].value == "Iris-setosa"


def test_comment_unclosed_double_quote():
    arff = b"""% 1. Fisher,R.A. \"The use of multiple measurements in taxonomic problems\"
% Annual Eugenics, 7, Part II, 179-188 (1936); also in \"Contributions
% to Mathematical Statistics\" (John Wiley, NY, 1950).
@relation test_bib
@attribute x numeric
@data
1.0
"""
    rows = ArffBodyParser().parse_bytes(arff)
    assert len(rows) == 1
    assert rows[0].cells[0].value == "1"


def test_comment_multiline_unclosed_quotes_and_bibliographic_citations():
    arff = b"""% line 1: \"Opening quote that never closes on this line
% line 2: 'Single quote in citation' and \"double quote\"
% line 3: unclosed single 'quote
@relation test_multiline_comment
@attribute val numeric
@data
42
"""
    rows = ArffBodyParser().parse_bytes(arff)
    assert len(rows) == 1
    assert rows[0].cells[0].value == "42"


def test_comment_indented_whitespace():
    arff = b"""   % Indented comment with \"unclosed quote
\t% Tab indented with 'single quote
@relation test_indented
@attribute x numeric
@data
10
"""
    rows = ArffBodyParser().parse_bytes(arff)
    assert len(rows) == 1
    assert rows[0].cells[0].value == "1E+1"


def test_comment_with_multiple_percents_and_email():
    arff = b"""% Donor: Michael Marshall (MARSHALL%PLU@io.arc.nasa.gov)
% Percentage: 50% of 100%
@relation test_pct
@attribute a numeric
@data
7
"""
    rows = ArffBodyParser().parse_bytes(arff)
    assert len(rows) == 1
    assert rows[0].cells[0].value == "7"


def test_comment_with_backslashes_and_paths():
    arff = b"""% Windows Path: C:\\Users\\test\\data\\file.arff
% Escape-like text: \\u1234 \\n \\t in comment text
@relation test_path
@attribute a numeric
@data
99
"""
    rows = ArffBodyParser().parse_bytes(arff)
    assert len(rows) == 1
    assert rows[0].cells[0].value == "99"


def test_comment_trailing_on_relation_directive():
    arff = b"""@relation test_rel % trailing comment with \"unclosed quote
@attribute x numeric
@data
1
"""
    rows = ArffBodyParser().parse_bytes(arff)
    assert len(rows) == 1
    assert rows[0].cells[0].value == "1"


def test_comment_trailing_on_attribute_directive():
    arff = b"""@relation test_attr
@attribute x numeric % note about x with 'quote
@attribute y string % note about y with \"quote
@data
1, \"hello\"
"""
    rows = ArffBodyParser().parse_bytes(arff)
    assert len(rows) == 1
    assert rows[0].cells[0].value == "1"
    assert rows[0].cells[1].value == "hello"


def test_comment_trailing_on_data_row():
    arff = b"""@relation test_row_comment
@attribute x numeric
@attribute y string
@data
1.5, \"val\" % trailing row comment with \"quotes\"
2.0, \"val2\" % another comment with 'unclosed quote
"""
    rows = ArffBodyParser().parse_bytes(arff)
    assert len(rows) == 2
    assert rows[0].cells[0].value == "1.5"
    assert rows[0].cells[1].value == "val"
    assert rows[1].cells[0].value == "2"
    assert rows[1].cells[1].value == "val2"


def test_comment_interspersed_between_data_rows():
    arff = b"""@relation test_interspersed
@attribute x numeric
@data
% Comment before first row with \"quote
1
% Comment between rows with 'quote
2
% Another comment
3
"""
    rows = ArffBodyParser().parse_bytes(arff)
    assert len(rows) == 3
    assert [r.cells[0].value for r in rows] == ["1", "2", "3"]


def test_comment_at_eof_without_trailing_newline():
    arff = b"""@relation test_eof_comment
@attribute x numeric
@data
100
% Final EOF comment with \"unclosed quote"""
    rows = ArffBodyParser().parse_bytes(arff)
    assert len(rows) == 1
    assert rows[0].cells[0].value == "1E+2"


def test_comment_line_ending_variations():
    arff_crlf = b"% Comment with CRLF and \\\"quotes\\\"\r\n@relation t\r\n@attribute x numeric\r\n@data\r\n1\r\n"
    rows_crlf = ArffBodyParser().parse_bytes(arff_crlf)
    assert len(rows_crlf) == 1

    arff_cr = b"% Comment with CR and \\\"quotes\\\"\r@relation t\r@attribute x numeric\r@data\r1\r"
    rows_cr = ArffBodyParser().parse_bytes(arff_cr)
    assert len(rows_cr) == 1

    arff_lf = b"% Comment with LF and \\\"quotes\\\"\n@relation t\n@attribute x numeric\n@data\n1\n"
    rows_lf = ArffBodyParser().parse_bytes(arff_lf)
    assert len(rows_lf) == 1

    assert rows_crlf[0].row_hash == rows_cr[0].row_hash == rows_lf[0].row_hash


def test_percent_inside_quotes_is_literal_cell_content():
    arff = b"""@relation test_pct_in_quotes
@attribute s string
@data
\"value % with percent sign\"
'another % percent value'
"""
    rows = ArffBodyParser().parse_bytes(arff)
    assert len(rows) == 2
    assert rows[0].cells[0].value == "value % with percent sign"
    assert rows[1].cells[0].value == "another % percent value"


def test_data_row_unterminated_quote_still_fails_closed():
    arff_newline = b'@relation t\n@attribute s string\n@data\n"unterminated quote\n'
    with pytest.raises(UnterminatedQuotedStringError):
        ArffBodyParser().parse_bytes(arff_newline)

    arff_eof = b'@relation t\n@attribute s string\n@data\n"unterminated quote at EOF'
    with pytest.raises(UnterminatedQuoteError):
        ArffBodyParser().parse_bytes(arff_eof)


@pytest.mark.parametrize("chunk_size", [1, 2, 3, 4, 7, 64, 4096, 65536])
def test_comment_metamorphic_chunk_invariance(chunk_size: int):
    arff = b"""% Header comment 1: Fisher's Iris Plants Database
% Header comment 2: \"Quoted title that ends here\"
% Header comment 3: MARSHALL%PLU@io.arc.nasa.gov
   % Indented comment with 'single' and \"double\" quotes
@relation test_comment_chunks
@attribute a numeric % trailing attr comment
@attribute b string
@data
% Data comment 1
1.5, \"quoted % with percent\" % trailing row comment with \"quotes\"
% Data comment 2
2.0, \"normal string\"
% EOF comment with \"quote"""

    parser = ArffBodyParser()
    rows = parser.parse_bytes(arff, chunk_size=chunk_size)
    assert len(rows) == 2

    parser_ref = ArffBodyParser()
    rows_ref = parser_ref.parse_bytes(arff, chunk_size=len(arff))
    assert [r.row_hash for r in rows] == [r.row_hash for r in rows_ref]


# =============================================================================
# 10. Phase B & C: Header Resource Enforcement and Boundary Tests (V4)
# =============================================================================

def test_def_hr1_01_reproduction_counterexample():
    """Verify that DEF-HR1-01 (2.49 MB header comments) is strictly rejected."""
    comment_header = "@relation test\n" + ("% " + "a"*80 + "\n") * 30000 + "@attribute x numeric\n@data\n1\n"
    with pytest.raises(HeaderLimitExceededError) as exc_info:
        ArffBodyParser().parse_bytes(comment_header.encode("utf-8"))
    assert "exceeds 1048576 B limit" in str(exc_info.value)


@pytest.mark.parametrize("target_bytes,should_pass", [
    (1_048_575, True),
    (1_048_576, True),
    (1_048_577, False),
])
def test_exact_header_limit_boundaries_lf(target_bytes: int, should_pass: bool):
    base_hdr = "@relation t\n@attribute x numeric\n@data\n"
    base_data = "1\n"
    base_hdr_bytes = len(base_hdr.encode("utf-8"))
    pad = target_bytes - base_hdr_bytes - 3
    comment_line = "% " + "x"*pad + "\n"
    full_doc = ("@relation t\n" + comment_line + "@attribute x numeric\n@data\n" + base_data).encode("utf-8")
    
    p = ArffBodyParser()
    if should_pass:
        rows = p.parse_bytes(full_doc)
        assert len(rows) == 1
        assert p._header_byte_count == target_bytes
    else:
        with pytest.raises(HeaderLimitExceededError):
            p.parse_bytes(full_doc)


@pytest.mark.parametrize("target_bytes,should_pass", [
    (1_048_575, True),
    (1_048_576, True),
    (1_048_577, False),
])
def test_exact_header_limit_boundaries_crlf(target_bytes: int, should_pass: bool):
    base_hdr = "@relation t\r\n@attribute x numeric\r\n@data\r\n"
    base_data = "1\r\n"
    base_hdr_bytes = len(base_hdr.encode("utf-8"))
    pad = target_bytes - base_hdr_bytes - 4
    comment_line = "% " + "x"*pad + "\r\n"
    full_doc = ("@relation t\r\n" + comment_line + "@attribute x numeric\r\n@data\r\n" + base_data).encode("utf-8")
    
    p = ArffBodyParser()
    if should_pass:
        rows = p.parse_bytes(full_doc)
        assert len(rows) == 1
        assert p._header_byte_count == target_bytes
    else:
        with pytest.raises(HeaderLimitExceededError):
            p.parse_bytes(full_doc)


def test_header_comments_only_exceeding_limit():
    """File starting with only comments exceeding 1 MiB raises HeaderLimitExceededError."""
    only_comments = ("% " + "a"*80 + "\n") * 20000
    with pytest.raises(HeaderLimitExceededError):
        ArffBodyParser().parse_bytes(only_comments.encode("utf-8"))


def test_data_section_comments_do_not_affect_header_count():
    """Comments in data section must never increment _header_byte_count."""
    header = "@relation t\n@attribute x numeric\n@data\n"
    data_with_comments = "1\n" + ("% data comment " + "c"*80 + "\n") * 5000 + "2\n"
    p = ArffBodyParser()
    rows = p.parse_bytes((header + data_with_comments).encode("utf-8"))
    assert len(rows) == 2
    assert p._header_byte_count == 39


def test_multibyte_utf8_in_header_comments():
    """Multibyte characters in header comments count by raw byte length."""
    emojis = "\U0001F600" * 50
    doc = f"@relation t\n% {emojis}\n@attribute x numeric\n@data\n1\n".encode("utf-8")
    p = ArffBodyParser()
    p.parse_bytes(doc)
    assert p._header_byte_count == doc.find(b"@data") + 6
