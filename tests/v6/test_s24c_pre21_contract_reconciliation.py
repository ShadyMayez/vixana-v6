"""PRE21 Dedicated Test Suite: Pre-S24C Contract Identity Reconciliation.

Verifies:
1. Feature-attestation schema canonicalization and negative matrix (Phase 1 & Phase 2).
2. Generation-semantics role separation and transitive cryptographic binding (Phase 3 & Phase 4).
3. Substitution and mutation negative matrix (Phase 10).
4. Treatment projection boundary invariants: scientific semantics in treatment vs verification evidence in governance (Phase 11).
5. Freeze Record V6 capability and governance-treatment separation (Phase 9).
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import re
from typing import Any

import pytest

from backend.automl.v6.canonical import canonical_bytes, canonical_digest
from backend.automl.v6.final_scientific_specification import (
    FEATURE_ATTESTATION_SCHEMA,
    GENERATION_SCHEMA,
    SCIENTIFIC_SPEC_SCHEMA_V6,
    FREEZE_RECORD_SCHEMA_V6,
    QUALIFICATION_SCHEMA_V6,
    TREATMENT_PROJECTION_SCHEMA_V6,
    parse_scientific_spec_v6,
    scientific_spec_digest_v6,
    scientific_spec_bytes_v6,
    scientific_treatment_projection_v6,
    scientific_treatment_digest_v6,
    parse_freeze_record_v6,
    verify_scientific_bindings,
    verify_freeze_record_direct_bindings_v6,
)
from tests.v6.test_s24c_pre12_qualification_v2 import fixture

D = lambda c: c * 64


def v2_candidate_fixture() -> tuple[dict[str, Any], dict[str, Any]]:
    return fixture()


def v6_candidate_fixture() -> tuple[dict[str, Any], dict[str, Any]]:
    spec, artifacts = fixture()
    spec["schema_version"] = SCIENTIFIC_SPEC_SCHEMA_V6
    spec["runtime"]["qualification"]["schema_version"] = QUALIFICATION_SCHEMA_V6
    q = artifacts["qualification"]
    q["schema_version"] = QUALIFICATION_SCHEMA_V6
    lin = {
        "schema_version": "vixana.v6.qualification-lineage/1.0",
        "artifact_classification": "DEVELOPMENT_TEST",
        "scientific_authority": False,
        "execution_authority": False,
        "events": [],
        "head_runtime": {"identity": spec["runtime"]["source_identity"], "file_count": 1},
    }
    artifacts["qualification_lineage"] = lin
    q["qualification_lineage"] = {
        "schema_version": lin["schema_version"],
        "path": "sealed/lineage.json",
        "canonical_digest": canonical_digest(lin),
        "raw_sha256": D("1"),
    }
    spec["runtime"]["qualification"]["canonical_digest"] = canonical_digest(q)
    return spec, artifacts


# =========================================================================
# 1. Feature Attestation Schema Tests (Phases 1, 2, 10)
# =========================================================================

def test_feature_attestation_constant_is_canonical():
    assert FEATURE_ATTESTATION_SCHEMA == "vixana.v6.q1_r15-feature-identity-attestation/1.0"


@pytest.mark.parametrize("schema_str", [
    "vixana.v6.q1_r15-feature-identity-attestation/1.0",
    "vixana.v6.q1_r14_r2-feature-identity-attestation/1.0",
    "vixana.v6.q1_r16-feature-identity-attestation/1.0",
    "vixana.v6.q1_r8-feature-identity-attestation/1.0",
    # Proven historical forms
    "vixana.v6.q1-r8-feature-identity-attestation/1.0",
    "vixana.v6.q1-r13-feature-identity-attestation/1.0",
])
def test_feature_schema_accepts_canonical_and_proven_historical(schema_str: str):
    spec, _ = v6_candidate_fixture()
    spec["feature_identity"]["attestation"]["schema_version"] = schema_str
    parsed = parse_scientific_spec_v6(spec)
    assert parsed["feature_identity"]["attestation"]["schema_version"] == schema_str


@pytest.mark.parametrize("invalid_schema", [
    "vixana.v7.q1_r15-feature-identity-attestation/1.0",           # wrong major version
    "other.v6.q1_r15-feature-identity-attestation/1.0",            # wrong namespace
    "vixana.v6.q1_r15-feature-identity-attestation/2.0",           # wrong attestation version
    "vixana.v6.q1_r-feature-identity-attestation/1.0",              # missing run number
    "vixana.v6.q1_r15_extra-feature-identity-attestation/1.0",     # arbitrary suffix
    "vixana.v6.q1__r15-feature-identity-attestation/1.0",          # double underscore
    "vixana.v6.q1--r15-feature-identity-attestation/1.0",          # double hyphen
    "vixana.v6.q1.r15-feature-identity-attestation/1.0",           # dot separator
    "vixana.v6.q1_r14-r2-feature-identity-attestation/1.0",        # mixed separators in retry
    "vixana.v6.q1-r14_r2-feature-identity-attestation/1.0",        # mixed separators
    "vixana.v6.q1_r15_r2_r3-feature-identity-attestation/1.0",     # multiple retry components
    "vixana.v6.q1_r15-generation-semantics-verification/1.0",     # wrong artifact role
    "vixana.v6.feature-identity/1.0",                             # section schema as attestation schema
])
def test_feature_schema_rejects_malformed_and_ambiguous_variants(invalid_schema: str):
    spec, _ = v6_candidate_fixture()
    spec["feature_identity"]["attestation"]["schema_version"] = invalid_schema
    with pytest.raises(ValueError, match="feature attestation schema"):
        parse_scientific_spec_v6(spec)


# =========================================================================
# 2. Generation Semantics Role Separation & Transitive Cryptographic Chain
# =========================================================================

def test_generation_semantics_binding_valid():
    spec, artifacts = v2_candidate_fixture()
    verify_scientific_bindings(spec, artifacts)


def test_generation_semantics_roles_are_distinct():
    spec, artifacts = v2_candidate_fixture()
    spec_artifact_schema = spec["model"]["generation_semantics_artifact"]["schema_version"]
    qual_evidence_schema = artifacts["qualification"]["evidence"]["generation_semantics"]["schema_version"]
    assert spec_artifact_schema == "vixana.v6.model-generation-semantics/1.0"
    assert qual_evidence_schema == "vixana.v6.q1_r12-generation-semantics-verification/1.0"
    assert spec_artifact_schema != qual_evidence_schema


def test_rejects_verification_report_substituted_for_semantic_artifact():
    spec, artifacts = v2_candidate_fixture()
    gen_ver = artifacts["generation_verification"]
    spec["model"]["generation_semantics_schema"] = gen_ver["schema_version"]
    spec["model"]["generation_semantics_artifact"] = {
        "schema_version": gen_ver["schema_version"],
        "path": "sealed/gen_ver.json",
        "canonical_digest": canonical_digest(gen_ver),
        "raw_sha256": D("9"),
    }
    with pytest.raises(ValueError):
        parse_scientific_spec_v6(spec)


def test_rejects_semantic_artifact_substituted_for_verification_report():
    spec, artifacts = v2_candidate_fixture()
    artifacts["qualification"]["evidence"]["generation_semantics"] = copy.deepcopy(
        spec["model"]["generation_semantics_artifact"]
    )
    spec["runtime"]["qualification"]["canonical_digest"] = canonical_digest(artifacts["qualification"])
    with pytest.raises(ValueError, match="qualification generation semantics verification schema"):
        verify_scientific_bindings(spec, artifacts)


def test_rejects_qualification_verifier_for_different_semantic_identity():
    spec, artifacts = v2_candidate_fixture()
    artifacts["generation_verification"]["model_generation_semantics_identity"] = D("f")
    artifacts["qualification"]["evidence"]["generation_semantics"]["canonical_digest"] = canonical_digest(
        artifacts["generation_verification"]
    )
    spec["runtime"]["qualification"]["canonical_digest"] = canonical_digest(artifacts["qualification"])
    with pytest.raises(ValueError, match="generation verification model identity mismatch"):
        verify_scientific_bindings(spec, artifacts)


def test_rejects_verification_report_missing_semantic_identity():
    spec, artifacts = v2_candidate_fixture()
    artifacts["generation_verification"].pop("model_generation_semantics_identity")
    artifacts["qualification"]["evidence"]["generation_semantics"]["canonical_digest"] = canonical_digest(
        artifacts["generation_verification"]
    )
    spec["runtime"]["qualification"]["canonical_digest"] = canonical_digest(artifacts["qualification"])
    with pytest.raises(ValueError, match="generation verification missing underlying semantic identity"):
        verify_scientific_bindings(spec, artifacts)


def test_rejects_verification_report_canonical_digest_mismatch():
    spec, artifacts = v2_candidate_fixture()
    artifacts["qualification"]["evidence"]["generation_semantics"]["canonical_digest"] = D("e")
    spec["runtime"]["qualification"]["canonical_digest"] = canonical_digest(artifacts["qualification"])
    with pytest.raises(ValueError, match="generation verification digest mismatch"):
        verify_scientific_bindings(spec, artifacts)


def test_rejects_verification_report_source_candidate_sha_mismatch():
    spec, artifacts = v2_candidate_fixture()
    artifacts["generation_verification"]["source_candidate_raw_sha256"] = D("9")
    artifacts["qualification"]["evidence"]["generation_semantics"]["canonical_digest"] = canonical_digest(
        artifacts["generation_verification"]
    )
    spec["runtime"]["qualification"]["canonical_digest"] = canonical_digest(artifacts["qualification"])
    with pytest.raises(ValueError, match="source candidate raw_sha256 mismatch"):
        verify_scientific_bindings(spec, artifacts)


def test_rejects_generation_options_mismatch():
    spec, artifacts = v2_candidate_fixture()
    artifacts["generation"]["explicit_options"]["temperature"] = 0.99
    artifacts["generation"]["canonical_digest"] = canonical_digest(artifacts["generation"])
    spec["model"]["generation_semantics_artifact"]["canonical_digest"] = artifacts["generation"]["canonical_digest"]
    spec["model"]["generation_semantics_identity"] = artifacts["generation"]["canonical_digest"]
    with pytest.raises(ValueError):
        verify_scientific_bindings(spec, artifacts)


def test_rejects_generation_semantics_identity_mismatch():
    spec, artifacts = v2_candidate_fixture()
    artifacts["generation"]["model_name"] = "corrupted_model_name"
    with pytest.raises(ValueError, match=r"(?:generation|reference|embedded artifact).*mismatch"):
        verify_scientific_bindings(spec, artifacts)


# =========================================================================
# 3. Treatment Projection Boundary Invariants (Phase 11)
# =========================================================================

def test_scientific_mutation_changes_treatment_digest():
    spec, _ = v6_candidate_fixture()
    base_t = scientific_treatment_digest_v6(spec)
    base_s = scientific_spec_digest_v6(spec)

    mutated = copy.deepcopy(spec)
    mutated["model"]["generation_semantics_identity"] = D("8")
    mutated["model"]["generation_semantics_artifact"]["canonical_digest"] = D("8")

    mutated_t = scientific_treatment_digest_v6(mutated)
    mutated_s = scientific_spec_digest_v6(mutated)
    assert mutated_t != base_t, "scientific semantic change must change treatment digest"
    assert mutated_s != base_s, "scientific semantic change must change spec digest"


def test_qualification_verification_mutation_preserves_treatment_digest():
    spec, _ = v6_candidate_fixture()
    base_t = scientific_treatment_digest_v6(spec)
    base_s = scientific_spec_digest_v6(spec)

    mutated_spec = copy.deepcopy(spec)
    mutated_spec["runtime"]["qualification"]["canonical_digest"] = D("7")

    mutated_t = scientific_treatment_digest_v6(mutated_spec)
    mutated_s = scientific_spec_digest_v6(mutated_spec)
    assert mutated_t == base_t, "qualification governance mutation must preserve treatment digest"
    assert mutated_s != base_s, "qualification governance mutation must alter spec digest"


# =========================================================================
# 4. Freeze Record V6 Capability & Separation (Phase 9)
# =========================================================================

def test_freeze_record_direct_bindings_valid():
    spec, _ = v6_candidate_fixture()
    raw = scientific_spec_bytes_v6(spec)
    raw_sha = hashlib.sha256(raw).hexdigest()
    spec_digest = scientific_spec_digest_v6(spec)
    treatment_digest = scientific_treatment_digest_v6(spec)

    record = {
        "schema_version": FREEZE_RECORD_SCHEMA_V6,
        "artifact_classification": "DEVELOPMENT_TEST",
        "experiment_id": spec["experiment"]["experiment_id"],
        "scientific_specification": {
            "schema_version": SCIENTIFIC_SPEC_SCHEMA_V6,
            "path": "sealed/spec.json",
            "canonical_digest": spec_digest,
            "raw_sha256": raw_sha,
        },
        "treatment_digest": treatment_digest,
        "runtime_source_identity": spec["runtime"]["source_identity"],
        "runtime_qualification": copy.deepcopy(spec["runtime"]["qualification"]),
        "pre_registration_request": copy.deepcopy(spec["pre_registration"]["request"]),
        "pre_registration_result": copy.deepcopy(spec["pre_registration"]["result"]),
        "freeze_timestamp_utc": "2026-09-27T10:00:00Z",
        "historical_transition_chain": [
            {"step_id": f"SYNTHETIC_{i}", "canonical_digest": D(str(i)), "raw_sha256": D(str(i))}
            for i in range(1, 6)
        ],
        "s24c_frozen": False,
        "real_workload_authorization_created": False,
        "scientific_execution_commitment_created": False,
        "canary_started": False,
        "confirmatory_execution_started": False,
    }
    parsed_record = parse_freeze_record_v6(record)
    assert parsed_record["treatment_digest"] == treatment_digest
    verify_freeze_record_direct_bindings_v6(record, spec, raw_sha)


def test_freeze_record_rejects_treatment_digest_mismatch():
    spec, _ = v6_candidate_fixture()
    raw = scientific_spec_bytes_v6(spec)
    raw_sha = hashlib.sha256(raw).hexdigest()
    record = {
        "schema_version": FREEZE_RECORD_SCHEMA_V6,
        "artifact_classification": "DEVELOPMENT_TEST",
        "experiment_id": spec["experiment"]["experiment_id"],
        "scientific_specification": {
            "schema_version": SCIENTIFIC_SPEC_SCHEMA_V6,
            "path": "sealed/spec.json",
            "canonical_digest": scientific_spec_digest_v6(spec),
            "raw_sha256": raw_sha,
        },
        "treatment_digest": D("9"),  # mismatched
        "runtime_source_identity": spec["runtime"]["source_identity"],
        "runtime_qualification": copy.deepcopy(spec["runtime"]["qualification"]),
        "pre_registration_request": copy.deepcopy(spec["pre_registration"]["request"]),
        "pre_registration_result": copy.deepcopy(spec["pre_registration"]["result"]),
        "freeze_timestamp_utc": "2026-09-27T10:00:00Z",
        "historical_transition_chain": [
            {"step_id": f"SYNTHETIC_{i}", "canonical_digest": D(str(i)), "raw_sha256": D(str(i))}
            for i in range(1, 6)
        ],
        "s24c_frozen": False,
        "real_workload_authorization_created": False,
        "scientific_execution_commitment_created": False,
        "canary_started": False,
        "confirmatory_execution_started": False,
    }
    with pytest.raises(ValueError, match="freeze V6 record/specification binding mismatch"):
        verify_freeze_record_direct_bindings_v6(record, spec, raw_sha)
