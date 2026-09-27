"""Read-only, non-scientific validation of successor preparation artifacts.

This contract has no run identifier, authority, commitment, model transport, or
worker capability. A qualification result is never a scientific preflight approval.
"""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .canonical import canonical_digest
from .feature_identity import FEATURE_IDENTITY_SCHEMA
from .gate4_policies import FeatureGrammarPolicy
from .materialization import DatasetExecutionMaterializationManifest, MATERIALIZER_IMPLEMENTATION_IDENTITY
from .materialization_parity import MaterializationParityAttestation, require_materialization_parity
from .runtime_source_identity import build_runtime_source_manifest
from .successor_context_projection import PROMPT_BUILDER_SCHEMA, PROJECTION_SCHEMA
from .successor_execution_contract import (
    DEVELOPMENT_FIXTURE, FINAL_INVENTORY, FINAL_PROJECTION, ROSTER_DIGEST, ROSTER_ID,
    SUCCESSOR_INVENTORY_SCHEMA, SUCCESSOR_SPEC_SCHEMA_V3, SUCCESSOR_AUTHORITY_SCHEMA_V2,
    QUALIFICATION_TEST_FIXTURE, artifact_reference, choice, digest, exact,
    identity, integer, ordered_tasks,
)
from .successor_isolation import SEARCH_ISOLATION_POLICY_SCHEMA
from .successor_qualification_v2 import (
    STABLE_MODEL_SOURCE_SCHEMA, final_successor_resource_binding,
    model_readiness_policy_binding, verify_stable_model_source,
    verify_structural_successor_capability,
)
from .successor_runner import SuccessorRunner
from .tier_c_campaign import get_qwen_tokenizer_identity


QUALIFICATION_REQUEST_SCHEMA = "vixana.v6.pre-registration-qualification-request/1.0"
QUALIFICATION_RESULT_SCHEMA = "vixana.v6.pre-registration-qualification-result/1.0"
QUALIFICATION_REQUEST_SCHEMA_V2 = "vixana.v6.pre-registration-qualification-request/2.0"
QUALIFICATION_RESULT_SCHEMA_V2 = "vixana.v6.pre-registration-qualification-result/2.0"
HISTORICAL_V1_RUNTIME_SOURCE_IDENTITY = "9bc367cbeeeb1779f3fb256571b08428f8ca270a6094cef71ea1509c505e6da4"
REAL_FINAL_PREPARATION = "REAL_FINAL_PREPARATION"
QUALIFICATION_POLICY_IDENTITY = canonical_digest({
    "schema_version": "vixana.v6.pre-registration-qualification-policy/1.0",
    "purpose": "READ_ONLY_VALIDATION",
    "required_inventory_class": FINAL_INVENTORY,
    "required_projection_class": FINAL_PROJECTION,
    "frozen_roster": ROSTER_DIGEST,
    "parity_count": 58,
})
_PROMPT_SOURCES = {
    "backend/automl/v6/successor_context_projection.py",
    "backend/automl/v6/agent_context.py",
    "backend/automl/v6/feature_identity.py",
    "backend/automl/v6/tier_c_campaign.py",
}


@dataclass(frozen=True, slots=True)
class PreRegistrationQualificationResult:
    schema_version: str
    qualification_request_digest: str
    qualification_id: str
    provenance: str
    runtime_source_identity: str
    roster_digest: str
    inventory_v2_digest: str
    context_projection_digest: str
    parity_attestation_inventory_digest: str
    feature_identity_schema: str
    tokenizer_identity: str
    prompt_builder_identity: str
    isolation_policy_identity: str
    qualification_policy_identity: str
    parity_attested_tasks: int
    validated_at_utc: str
    result: str


@dataclass(frozen=True, slots=True)
class PreRegistrationQualificationResultV2(PreRegistrationQualificationResult):
    runtime_source_file_count: int
    successor_execution_spec_schema: str
    workload_authorization_schema: str
    ollama_runtime_bundle_identity: str
    model_metadata_identity: str
    model_generation_semantics_identity: str
    external_attestor_identity: str
    model_runtime_readiness_policy_identity: str
    resource_policy_identity: str
    stable_model_identity_source_digest: str
    structural_contract_verification_digest: str


def parse_pre_registration_request(value: object) -> dict[str, Any]:
    legacy_fields = {
        "schema_version", "qualification_id", "provenance", "purpose",
        "roster_id", "roster_digest", "roster_count", "roster_order",
        "runtime_source_identity", "runtime_identity_manifest_digest",
        "materialization_inventory", "context_projection", "feature_identity_schema",
        "tokenizer_identity", "prompt_builder", "feature_program_grammar_identity",
        "materializer", "parity_attestation_inventory_digest", "isolation_policy",
        "qualification_policy_identity",
    }
    if type(value) is not dict:
        raise ValueError("pre-registration qualification request must be an object")
    schema = choice(value.get("schema_version"), {
        QUALIFICATION_REQUEST_SCHEMA, QUALIFICATION_REQUEST_SCHEMA_V2,
    }, "qualification schema")
    if schema == QUALIFICATION_REQUEST_SCHEMA_V2:
        legacy_fields |= {
            "runtime_source_file_count", "successor_execution_spec_schema",
            "workload_authorization_schema", "ollama_runtime_bundle_identity",
            "model_metadata_identity", "model_generation_semantics_identity",
            "external_attestor_identity", "model_runtime_readiness_policy_identity",
            "resource_policy_identity", "stable_model_identity_source",
        }
    request = exact(value, legacy_fields, "pre-registration qualification request")
    if schema == QUALIFICATION_REQUEST_SCHEMA_V2:
        integer(request["runtime_source_file_count"], "runtime source file count")
        choice(request["successor_execution_spec_schema"], {SUCCESSOR_SPEC_SCHEMA_V3}, "successor specification schema")
        choice(request["workload_authorization_schema"], {SUCCESSOR_AUTHORITY_SCHEMA_V2}, "successor authority schema")
        for name in (
            "ollama_runtime_bundle_identity", "model_metadata_identity",
            "model_generation_semantics_identity", "external_attestor_identity",
            "model_runtime_readiness_policy_identity", "resource_policy_identity",
        ):
            digest(request[name], name)
        artifact_reference(request["stable_model_identity_source"],
                           "stable_model_identity_source", STABLE_MODEL_SOURCE_SCHEMA)
    identity(request["qualification_id"], "qualification_id")
    choice(request["provenance"], {QUALIFICATION_TEST_FIXTURE, REAL_FINAL_PREPARATION}, "provenance")
    choice(request["purpose"], {"READ_ONLY_VALIDATION"}, "purpose")
    choice(request["roster_id"], {ROSTER_ID}, "roster_id")
    choice(request["roster_digest"], {ROSTER_DIGEST}, "roster_digest")
    if integer(request["roster_count"], "roster_count") != 58:
        raise ValueError("qualification requires N58")
    ordered_tasks(request["roster_order"], "qualification roster")
    for name in ("runtime_source_identity", "runtime_identity_manifest_digest", "tokenizer_identity",
                 "feature_program_grammar_identity", "parity_attestation_inventory_digest"):
        digest(request[name], name)
    if request["runtime_source_identity"] != request["runtime_identity_manifest_digest"]:
        raise ValueError("runtime identity manifest mismatch")
    artifact_reference(request["materialization_inventory"], "materialization_inventory", SUCCESSOR_INVENTORY_SCHEMA)
    artifact_reference(request["context_projection"], "context_projection", PROJECTION_SCHEMA)
    choice(request["feature_identity_schema"], {FEATURE_IDENTITY_SCHEMA}, "feature_identity_schema")
    prompt = exact(request["prompt_builder"], {"schema_version", "identity", "source_sha256s"}, "prompt_builder")
    choice(prompt["schema_version"], {PROMPT_BUILDER_SCHEMA}, "prompt_builder schema")
    sources = exact(prompt["source_sha256s"], _PROMPT_SOURCES, "prompt_builder source files")
    for path, source_digest in sources.items():
        digest(source_digest, path)
    digest(prompt["identity"], "prompt_builder identity")
    if prompt["identity"] != canonical_digest(sources):
        raise ValueError("prompt builder source identity mismatch")
    materializer = exact(request["materializer"], {"identity", "version", "source_sha256"}, "materializer")
    choice(materializer["identity"], {MATERIALIZER_IMPLEMENTATION_IDENTITY}, "materializer identity")
    identity(materializer["version"], "materializer version")
    digest(materializer["source_sha256"], "materializer source")
    isolation = exact(request["isolation_policy"], {
        "policy_schema", "policy_source_sha256", "primitive_type",
    }, "isolation policy")
    choice(isolation["policy_schema"], {SEARCH_ISOLATION_POLICY_SCHEMA}, "isolation policy schema")
    choice(isolation["primitive_type"], {"bubblewrap"}, "isolation primitive")
    digest(isolation["policy_source_sha256"], "isolation policy source")
    choice(request["qualification_policy_identity"], {QUALIFICATION_POLICY_IDENTITY}, "qualification policy")
    return request


def _fixture_roster_entries(inventory: dict[str, Any]) -> dict[int, dict[str, Any]]:
    """Build a test-only source baseline; production always uses the frozen roster."""
    entries = {}
    for task in inventory["tasks"]:
        entries[task["task_id"]] = {
            "openml_dataset_id": task["dataset_id"],
            "snapshot_manifest_digest": task["source_snapshot_digest"],
            "snapshot_manifest_path": task["source_snapshot_path"],
            "physical_dataset_content_digest": task["source_arff_sha256"],
            "physical_dataset_artifact": task["source_arff_path"],
            "task_manifest_digest": task["task_manifest_digest"],
            "task_manifest_path": task["task_manifest_path"],
            "development_nested_split_manifest_digest": task["split_manifest_digest"],
            "development_nested_split_manifest_path": task["split_manifest_path"],
        }
    return entries


def qualify_final_preparation_artifacts(
    repo_root: Path,
    request_path: Path,
    expected_request_digest: str,
    *,
    qualification_test_mode: bool = False,
) -> PreRegistrationQualificationResult | PreRegistrationQualificationResultV2:
    """Validate a complete final preparation graph without allocating state.

    Test mode is confined to a temporary root and returns test-provenance evidence.
    It cannot turn a synthetic source graph into real final preparation evidence.
    """
    root = Path(repo_root).resolve(strict=True)
    if qualification_test_mode and not root.is_relative_to(Path(tempfile.gettempdir()).resolve()):
        raise ValueError("qualification fixture mode requires a temporary test root")
    digest(expected_request_digest, "expected request digest")
    verifier = SuccessorRunner(root, development_test_mode=qualification_test_mode)
    request_root = verifier.preparation_root / "qualification_requests"
    source = verifier._confined_file(request_path, request_root)
    raw, _ = verifier._read_json(source, limit=1024 * 1024)
    if canonical_digest(raw) != expected_request_digest:
        raise ValueError("qualification request digest mismatch")
    request = parse_pre_registration_request(raw)
    required_provenance = QUALIFICATION_TEST_FIXTURE if qualification_test_mode else REAL_FINAL_PREPARATION
    if request["provenance"] != required_provenance:
        raise ValueError("qualification fixture provenance mismatch")
    order, frozen_entries = verifier._verify_roster(request)
    runtime = build_runtime_source_manifest(root)
    if runtime["canonical_digest"] != request["runtime_source_identity"]:
        raise ValueError("qualification runtime source identity mismatch")
    v2_source: dict[str, Any] | None = None
    if request["schema_version"] == QUALIFICATION_REQUEST_SCHEMA_V2:
        if len(runtime["files"]) != request["runtime_source_file_count"]:
            raise ValueError("qualification runtime source file count mismatch")
        stable_raw = verifier._read_reference(
            request["stable_model_identity_source"], root=verifier.preparation_root,
            limit=1024 * 1024,
        )
        v2_source = verify_stable_model_source(
            stable_raw, qualification_test_mode=qualification_test_mode,
        )
        for name in (
            "ollama_runtime_bundle_identity", "model_metadata_identity",
            "model_generation_semantics_identity", "external_attestor_identity",
        ):
            if request[name] != v2_source[name]:
                raise ValueError(f"qualification {name} differs from stable model source")
        if v2_source["tokenizer_identity"] != request["tokenizer_identity"]:
            raise ValueError("stable model tokenizer identity mismatch")
        if (request["model_runtime_readiness_policy_identity"] !=
                model_readiness_policy_binding(request["external_attestor_identity"])["canonical_digest"]):
            raise ValueError("qualification model readiness policy identity mismatch")
        if request["resource_policy_identity"] != final_successor_resource_binding()["canonical_digest"]:
            raise ValueError("qualification resource policy identity mismatch")
    source_hashes = {entry["path"]: entry["raw_sha256"] for entry in runtime["files"]}
    required_sources = {
        **request["prompt_builder"]["source_sha256s"],
        "backend/automl/v6/materialization.py": request["materializer"]["source_sha256"],
        "backend/automl/v6/successor_isolation.py": request["isolation_policy"]["policy_source_sha256"],
    }
    if any(source_hashes.get(path) != expected for path, expected in required_sources.items()):
        raise ValueError("qualification source component identity mismatch")
    if get_qwen_tokenizer_identity() != request["tokenizer_identity"]:
        raise ValueError("qualification tokenizer identity mismatch")
    if FeatureGrammarPolicy().digest != request["feature_program_grammar_identity"]:
        raise ValueError("qualification grammar identity mismatch")
    inventory = verifier._read_reference(
        request["materialization_inventory"], root=verifier.preparation_root,
        limit=32 * 1024 * 1024,
    )
    projection = verifier._read_reference(request["context_projection"], root=verifier.preparation_root)
    # This local projection uses only read-only artifact checks. The strict
    # scientific specification parser does not accept this operational domain.
    validation_fields = {
        "task_role": "PRE_REGISTRATION_QUALIFICATION",
        "roster_order": request["roster_order"],
        "runtime_source_identity": request["runtime_source_identity"],
        "runtime_identity_manifest_digest": request["runtime_identity_manifest_digest"],
        "materializer": request["materializer"],
        "feature_identity_schema": request["feature_identity_schema"],
        "context_projection": request["context_projection"],
        "tokenizer": {"identity": request["tokenizer_identity"]},
        "prompt_builder": request["prompt_builder"],
        "feature_program_grammar": {"identity": request["feature_program_grammar_identity"]},
        "context_budget_tokens": 6144,
    }
    projection_tasks = verifier._verify_projection(validation_fields, projection, order)
    roster_entries = _fixture_roster_entries(inventory) if qualification_test_mode else frozen_entries
    verifier._verify_inventory(validation_fields, inventory, projection_tasks, order, roster_entries)
    if (request["schema_version"] == QUALIFICATION_REQUEST_SCHEMA
            and not qualification_test_mode
            and request["runtime_source_identity"] != HISTORICAL_V1_RUNTIME_SOURCE_IDENTITY):
        raise ValueError("pre-registration V1 is confined to its historical runtime domain")
    parity_inventory = [
        {"task_id": task["task_id"], "digest": task["parity_attestation_digest"]}
        for task in inventory["tasks"]
    ]
    if canonical_digest(parity_inventory) != request["parity_attestation_inventory_digest"]:
        raise ValueError("parity attestation inventory identity mismatch")
    for task in inventory["tasks"]:
        manifest_path = verifier._relative_file(task["materialization_manifest_path"], verifier.preparation_root)
        manifest_raw, _ = verifier._read_json(manifest_path, limit=32 * 1024 * 1024)
        manifest = DatasetExecutionMaterializationManifest.from_dict(manifest_raw)
        if (set(manifest_raw) != set(manifest.to_dict())
                or canonical_digest(manifest_raw) != task["materialization_manifest_digest"]):
            raise ValueError("qualification materialization manifest schema or digest mismatch")
        status = manifest.parity_verification_result.get("status")
        parity_path = verifier._relative_file(task["parity_attestation_path"], verifier.parity_root)
        parity_raw, _ = verifier._read_json(parity_path, limit=1024 * 1024)
        parity = MaterializationParityAttestation(**parity_raw)
        if qualification_test_mode:
            if status != QUALIFICATION_TEST_FIXTURE or parity.parity_checker_identity != "qualification-test-checker":
                raise ValueError("qualification fixture provenance absent")
        elif (status in {DEVELOPMENT_FIXTURE, QUALIFICATION_TEST_FIXTURE}
              or parity.parity_checker_identity in {"development-test-checker", "qualification-test-checker"}):
            raise ValueError("test fixture cannot become final preparation")
        else:
            require_materialization_parity(manifest, parity, task["split_manifest_digest"])
    capability = (
        verify_structural_successor_capability(request, v2_source, inventory, projection)
        if v2_source is not None else None
    )
    result_fields = dict(
        schema_version=(QUALIFICATION_RESULT_SCHEMA_V2 if v2_source is not None else QUALIFICATION_RESULT_SCHEMA),
        qualification_request_digest=expected_request_digest,
        qualification_id=request["qualification_id"],
        provenance=request["provenance"],
        runtime_source_identity=runtime["canonical_digest"],
        roster_digest=ROSTER_DIGEST,
        inventory_v2_digest=request["materialization_inventory"]["canonical_digest"],
        context_projection_digest=request["context_projection"]["canonical_digest"],
        parity_attestation_inventory_digest=request["parity_attestation_inventory_digest"],
        feature_identity_schema=request["feature_identity_schema"],
        tokenizer_identity=request["tokenizer_identity"],
        prompt_builder_identity=request["prompt_builder"]["identity"],
        isolation_policy_identity=canonical_digest(request["isolation_policy"]),
        qualification_policy_identity=QUALIFICATION_POLICY_IDENTITY,
        parity_attested_tasks=58,
        validated_at_utc=datetime.now(timezone.utc).isoformat(),
        result="READ_ONLY_VALIDATION_PASS",
    )
    if v2_source is None:
        return PreRegistrationQualificationResult(**result_fields)
    return PreRegistrationQualificationResultV2(
        **result_fields,
        runtime_source_file_count=request["runtime_source_file_count"],
        successor_execution_spec_schema=request["successor_execution_spec_schema"],
        workload_authorization_schema=request["workload_authorization_schema"],
        ollama_runtime_bundle_identity=request["ollama_runtime_bundle_identity"],
        model_metadata_identity=request["model_metadata_identity"],
        model_generation_semantics_identity=request["model_generation_semantics_identity"],
        external_attestor_identity=request["external_attestor_identity"],
        model_runtime_readiness_policy_identity=request["model_runtime_readiness_policy_identity"],
        resource_policy_identity=request["resource_policy_identity"],
        stable_model_identity_source_digest=canonical_digest(v2_source),
        structural_contract_verification_digest=capability["canonical_digest"],
    )
