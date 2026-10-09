"""Producer gate for the versioned Python–Java response boundary."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from scripts.successor_preparation import arff_reference_subset_protocol_r2 as r2


RAW = b"@relation f\n@attribute x numeric\n@data\n"
VALID_RESPONSE = {
    "fixture_id": "0", "status": "PARSED", "relation": "f", "attribute_count": 1,
    "attributes": [{"name": "x", "type": "numeric", "nominal_values": None}],
}


def injected(stdout: str, returncode: int = 0) -> dict:
    with patch.object(r2.subprocess, "run", return_value=SimpleNamespace(
        stdout=stdout, stderr="synthetic diagnostic", returncode=returncode,
    )):
        return r2.assess(RAW)


@pytest.mark.parametrize("count", [True, False, None, "1", 1.0, -1, 2])
def test_attribute_count_has_exact_integer_semantics(count: object) -> None:
    payload = {**VALID_RESPONSE, "attribute_count": count}
    result = injected(json.dumps(payload) + "\n")
    assert result["status"] == "REFERENCE_PARSE_FAILED"
    assert result["authoritative_schema_sha256"] is None


@pytest.mark.parametrize("stdout", [
    "", "{}\n", "[]\n", "null\n", '{"fixture_id":"0"',
    '{"fixture_id":"0","fixture_id":"0"}\n',
])
def test_malformed_framing_and_structure_fail_closed(stdout: str) -> None:
    result = injected(stdout)
    assert result["status"] == "REFERENCE_PARSE_FAILED"
    assert result["diagnostic_schema"] is None
    assert result["authoritative_schema_sha256"] is None


def test_null_attribute_type_and_wrong_identity_fail_closed() -> None:
    payload = json.loads(json.dumps(VALID_RESPONSE))
    payload["attributes"][0]["type"] = None
    assert injected(json.dumps(payload) + "\n")["status"] == "REFERENCE_PARSE_FAILED"
    payload = {**VALID_RESPONSE, "fixture_id": "1"}
    assert injected(json.dumps(payload) + "\n")["status"] == "REFERENCE_PARSE_FAILED"


def test_supported_real_weka_response_remains_diagnostic() -> None:
    if not r2.WEKA_JAR.is_file():
        pytest.skip("pinned Weka JAR unavailable")
    first, second = r2.assess_many([RAW, RAW])
    assert first == second
    assert first["status"] == "PROTOTYPE_SUBSET_VALIDATED"
    assert first["reference_parser_invoked"] is True
    assert first["authoritative_schema_sha256"] is None
    assert first["scientific_schema_admitted"] is False


def test_unsupported_header_does_not_dispatch_to_weka() -> None:
    with patch.object(r2.subprocess, "run") as run:
        result = r2.assess(b"@relation f\n@attribute x {a,b}\n@data\n")
    run.assert_not_called()
    assert result["status"] == "OUTSIDE_PROTOTYPE_SUBSET"
    assert result["authoritative_schema_sha256"] is None
