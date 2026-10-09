"""Producer tests for the isolated synthetic Weka subset prototype."""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts.successor_preparation import arff_reference_subset_prototype1 as prototype


VALID = b"@relation f\n@attribute z real\n@attribute a integer\n@data\n"


def test_supported_header_preserves_source_and_frozen_canonical_order() -> None:
    if not prototype.WEKA_JAR.is_file():
        pytest.skip("pinned diagnostic Weka JAR unavailable")
    first, second = prototype.assess_many([VALID, VALID])
    assert first == second
    assert first["status"] == "PROTOTYPE_SUBSET_VALIDATED"
    assert first["reference_parser_invoked"] is True
    assert [c["name"] for c in first["diagnostic_schema"]["source_columns"]] == ["z", "a"]
    assert [c["name"] for c in first["diagnostic_schema"]["canonical_columns"]] == ["a", "z"]
    assert {c["type"] for c in first["diagnostic_schema"]["canonical_columns"]} == {"numeric"}
    assert first["authoritative_schema_sha256"] is None
    assert first["scientific_schema_admitted"] is False


@pytest.mark.parametrize("raw", [
    b"@relation f\n@attribute x numeric\n@attribute x real\n@data\n",
    b"@relation f\n@attribute x {a,b}\n@data\n",
    b"@relation f\r\r\n@attribute x numeric\n@data\n",
    b"@relation f\r\n@attribute x numeric\n@data\n",
    b"@relation f\n@attribute x numeric\n@data\n1\n",
    "@relation f\n@attribute a\u2003b numeric\n@data\n".encode(),
])
def test_unsupported_header_never_reaches_weka_or_digest(raw: bytes) -> None:
    result = prototype.assess(raw)
    assert result["status"] == "OUTSIDE_PROTOTYPE_SUBSET"
    assert result["reference_parser_invoked"] is False
    assert result["diagnostic_schema"] is None
    assert result["authoritative_schema_sha256"] is None


def test_invalid_utf8_is_not_replaced() -> None:
    result = prototype.assess(b"@relation f\n@attribute x\xff numeric\n@data\n")
    assert result["status"] == "INVALID_HEADER"
    assert result["reference_parser_invoked"] is False
    assert result["authoritative_schema_sha256"] is None


def test_reference_disagreement_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(prototype, "_weka_batch", lambda approved: {
        0: {"status": "PARSED", "relation": "f", "attribute_count": 2,
            "attributes": [{"name": "z", "type": "numeric", "nominal_values": None},
                           {"name": "wrong", "type": "numeric", "nominal_values": None}]}
    })
    result = prototype.assess(VALID)
    assert result["status"] == "REFERENCE_SEMANTIC_MISMATCH"
    assert result["diagnostic_schema"] is None
    assert result["authoritative_schema_sha256"] is None


def test_missing_pinned_runtime_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(prototype, "WEKA_JAR", Path("/tmp/nonexistent-weka-subset-jar"))
    result = prototype.assess(VALID)
    assert result["status"] == "DEPENDENCY_UNAVAILABLE"
    assert result["diagnostic_schema"] is None
    assert result["authoritative_schema_sha256"] is None
