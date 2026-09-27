"""PRE9: strict versioned read-only successor qualification contracts."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.successor_qualification import (
    QUALIFICATION_REQUEST_SCHEMA_V2,
    parse_pre_registration_request,
)
from backend.automl.v6.successor_qualification_v2 import (
    final_successor_resource_binding,
    model_readiness_policy_binding,
)


HISTORICAL = Path(
    "backend/outputs/successor_preparation/qualification_requests/q1_r6_final_n58.json"
)


def test_historical_v1_request_remains_strict_and_digest_stable() -> None:
    old = json.loads(HISTORICAL.read_text())
    assert canonical_digest(old) == "82fb93590f1c7fd953b3dd0146c808c9b6f68b5b63f09e7a4e9661d3e3fdcf42"
    assert parse_pre_registration_request(old) == old
    with pytest.raises(ValueError, match="unknown"):
        parse_pre_registration_request({**old, "model_metadata_identity": "a" * 64})
    result_path = Path("backend/outputs/successor_preparation/q1_r6/pre_registration_qualification_result.json")
    result = json.loads(result_path.read_text())
    assert result["schema_version"] == "vixana.v6.pre-registration-qualification-result/1.0"
    assert canonical_digest(result) == "ba099126cb13ec40db2d03cafeac7aef26038f11e45262e3bdf7150dd551c20c"


def test_v2_requires_every_post_pre8_binding_and_rejects_unknown_fields() -> None:
    old = json.loads(HISTORICAL.read_text())
    attestor = "1c0fe8d52b31be418300e195f4263c21d7bc00edfa4ceaacce0ce47cc3a9d850"
    candidate = {
        **old,
        "schema_version": QUALIFICATION_REQUEST_SCHEMA_V2,
        "runtime_source_file_count": 75,
        "successor_execution_spec_schema": "vixana.v6.successor-execution-spec/3.0",
        "workload_authorization_schema": "vixana.v6.successor-workload-authorization/2.0",
        "ollama_runtime_bundle_identity": "a" * 64,
        "model_metadata_identity": "b" * 64,
        "model_generation_semantics_identity": "c" * 64,
        "external_attestor_identity": attestor,
        "model_runtime_readiness_policy_identity": model_readiness_policy_binding(attestor)["canonical_digest"],
        "resource_policy_identity": final_successor_resource_binding()["canonical_digest"],
        "stable_model_identity_source": {
            "schema_version": "vixana.v6.stable-model-runtime-identity/1.0",
            "path": "backend/outputs/successor_preparation/synthetic_model_identity.json",
            "canonical_digest": "d" * 64,
            "raw_sha256": "e" * 64,
        },
    }
    assert parse_pre_registration_request(candidate) == candidate
    for field in set(candidate) - set(old):
        if field == "schema_version":
            continue
        missing = copy.deepcopy(candidate)
        missing.pop(field)
        with pytest.raises(ValueError):
            parse_pre_registration_request(missing)
    with pytest.raises(ValueError, match="unknown"):
        parse_pre_registration_request({**candidate, "unrecognized": 1})
    with pytest.raises(ValueError):
        parse_pre_registration_request({**candidate, "runtime_source_file_count": True})
    assert canonical_digest(candidate) == canonical_digest(dict(reversed(list(candidate.items()))))


def test_frozen_policy_bindings_have_no_volatile_receipt_fields() -> None:
    attestor = "1c0fe8d52b31be418300e195f4263c21d7bc00edfa4ceaacce0ce47cc3a9d850"
    readiness = model_readiness_policy_binding(attestor)
    resource = final_successor_resource_binding()
    assert readiness["max_age_seconds"] == 120
    assert readiness["receipt_path"] == "/var/lib/vixana/ollama_runtime_readiness.json"
    assert not {"pid", "boot_id", "observed_unix_seconds", "process_starttime_ticks"} & readiness.keys()
    assert resource["worker_policy"]["max_input_materialization_bytes"] == 734_003_200
    assert resource["worker_policy"]["per_attempt_wall_seconds"] == 120.0
    assert resource["model_request_timeout_seconds"] == 300.0
