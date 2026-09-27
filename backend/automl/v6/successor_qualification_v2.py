"""Stable post-PRE8 bindings for read-only successor qualification V2.

These descriptors describe existing policies. They contain no host receipt,
experiment identity, authority, execution capability, or scientific result.
"""

from __future__ import annotations

from dataclasses import asdict, replace
import copy
import hashlib
import json
import stat
from pathlib import Path
from typing import Any

from .canonical import canonical_digest
from .gate6_resources import ResourceExecutionPolicy
from .successor_execution_contract import (
    DEVELOPMENT_FIXTURE, ROSTER_DIGEST, ROSTER_ID,
    SUCCESSOR_AUTHORITY_SCHEMA_V2, SUCCESSOR_GRAMMAR_SCHEMA,
    SUCCESSOR_OUTPUT_POLICY_SCHEMA, SUCCESSOR_SPEC_SCHEMA_V3,
    SUCCESSOR_TOKENIZER_SCHEMA, choice, digest, exact, identity,
    parse_successor_authority, parse_successor_spec, treatment_digest,
)
from .successor_request_slots import build_request_slots, validate_request_slots
from .successor_model_identity import (
    build_generation_semantics_identity, build_model_metadata_identity,
    build_ollama_bundle_identity,
)
from .successor_runtime_readiness import (
    PRODUCTION_EXECUTABLE, PRODUCTION_LIBRARIES, PRODUCTION_RECEIPT, _api,
)
from .sealed_artifact import require_no_symlink_components


STABLE_MODEL_SOURCE_SCHEMA = "vixana.v6.stable-model-runtime-identity/1.0"
READINESS_BINDING_SCHEMA = "vixana.v6.model-runtime-readiness-policy-binding/1.0"
RESOURCE_BINDING_SCHEMA = "vixana.v6.successor-prospective-resource-binding/1.0"
INSTALLED_ATTESTOR = Path("/usr/local/libexec/vixana-ollama-runtime-attest")
PRE8_STABLE_CANDIDATE = {
    "model_name": "qwen2.5-coder:3b-instruct-q4_K_M",
    "model_digest": "f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225",
    "server_version": "0.24.0",
    "ollama_runtime_bundle_identity": "edc70bc7f08bdc0626bdccac2049ca4ba07ea8aea628f9b8df6315d61434c51e",
    "model_metadata_identity": "36e41d41a2d34ae5653fbe6275a5a8e0d1d2e6731afbd570edca1bc1a2778ced",
    "model_generation_semantics_identity": "df1f3fcd7fff0c4345af8a7a26b2b908456be84fcd8c0d5198acde81a4c62c21",
    "external_attestor_identity": "1c0fe8d52b31be418300e195f4263c21d7bc00edfa4ceaacce0ce47cc3a9d850",
}


def model_readiness_policy_binding(attestor_sha256: str) -> dict[str, Any]:
    """Identity of PRE8's fixed-path, 120-second ordinary verification policy."""
    digest(attestor_sha256, "attestor SHA")
    payload = {
        "schema_version": READINESS_BINDING_SCHEMA,
        "spec_policy_schema": "vixana.v6.ollama-runtime-readiness-policy/1.0",
        "attestor_sha256": attestor_sha256,
        "max_age_seconds": 120,
        "receipt_path": str(PRODUCTION_RECEIPT),
        "receipt_parent_owner_uid": 0,
        "receipt_owner_uid": 0,
        "forbidden_group_other_write_mask": 0o022,
        "trusted_service": "ollama.service",
        "listener": "127.0.0.1:11434",
        "executable_path": str(PRODUCTION_EXECUTABLE),
        "library_root": str(PRODUCTION_LIBRARIES),
        "boot_pid_starttime_binding": True,
        "installed_bundle_rehash": True,
        "live_version_tags_show_recheck": True,
        "behavior_environment_required": {},
    }
    return {**payload, "canonical_digest": canonical_digest(payload)}


def frozen_successor_resource_policy() -> ResourceExecutionPolicy:
    """The already-selected prospective worker limits, using existing controls."""
    return replace(
        ResourceExecutionPolicy.default_policy(),
        per_attempt_wall_seconds=120.0,
        max_input_materialization_bytes=734_003_200,
        max_control_bundle_bytes=33_554_432,
        policy_version="2.0.0",
        schema_version="vixana.v6.resource-execution-policy/2.0",
    )


def final_successor_resource_binding() -> dict[str, Any]:
    policy = frozen_successor_resource_policy()
    payload = {
        "schema_version": RESOURCE_BINDING_SCHEMA,
        "worker_policy": asdict(policy),
        "worker_policy_digest": policy.digest,
        "model_request_timeout_seconds": 300.0,
    }
    return {**payload, "canonical_digest": canonical_digest(payload)}


def verify_stable_model_source(value: object, *, qualification_test_mode: bool) -> dict[str, Any]:
    """Verify self-consistency, then independently inspect installed metadata in production."""
    source = exact(value, {
        "schema_version", "model_name", "model_digest", "server_version",
        "ollama_runtime_bundle_identity", "model_metadata_identity",
        "model_generation_semantics_identity", "tokenizer_identity",
        "format_schema_digest", "explicit_options", "expected_environment",
        "external_attestor_identity",
    }, "stable model identity source")
    choice(source["schema_version"], {STABLE_MODEL_SOURCE_SCHEMA}, "stable model source schema")
    identity(source["model_name"], "stable model name")
    identity(source["server_version"], "stable server version")
    for name in (
        "model_digest", "ollama_runtime_bundle_identity", "model_metadata_identity",
        "model_generation_semantics_identity", "tokenizer_identity", "format_schema_digest",
        "external_attestor_identity",
    ):
        digest(source[name], name)
    if source["expected_environment"] != {"OLLAMA_*": {}}:
        raise ValueError("stable model behavior environment must be empty")
    semantics = build_generation_semantics_identity(
        model_name=source["model_name"], model_digest=source["model_digest"],
        model_metadata_digest=source["model_metadata_identity"],
        runtime_bundle_digest=source["ollama_runtime_bundle_identity"],
        server_version=source["server_version"], tokenizer_identity=source["tokenizer_identity"],
        format_schema_digest=source["format_schema_digest"],
        options=source["explicit_options"], expected_environment=source["expected_environment"],
    )
    if semantics["canonical_digest"] != source["model_generation_semantics_identity"]:
        raise ValueError("stable generation semantics identity mismatch")
    if qualification_test_mode:
        return source
    if any(source[name] != expected for name, expected in PRE8_STABLE_CANDIDATE.items()):
        raise ValueError("stable model source differs from approved PRE8 candidate")
    require_no_symlink_components(INSTALLED_ATTESTOR)
    helper_info = INSTALLED_ATTESTOR.stat()
    parent_info = INSTALLED_ATTESTOR.parent.stat()
    if (not stat.S_ISREG(helper_info.st_mode) or helper_info.st_uid != 0
            or helper_info.st_mode & 0o022 or parent_info.st_uid != 0
            or parent_info.st_mode & 0o022):
        raise ValueError("untrusted installed attestor")
    sha = hashlib.sha256()
    with INSTALLED_ATTESTOR.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            sha.update(block)
    if sha.hexdigest() != source["external_attestor_identity"]:
        raise ValueError("installed attestor identity mismatch")
    bundle = build_ollama_bundle_identity(PRODUCTION_EXECUTABLE, PRODUCTION_LIBRARIES)
    if bundle["canonical_digest"] != source["ollama_runtime_bundle_identity"]:
        raise ValueError("installed runtime bundle identity mismatch")
    if _api("/api/version").get("version") != source["server_version"]:
        raise ValueError("model server version mismatch")
    tags = _api("/api/tags").get("models", [])
    matches = [row for row in tags if row.get("name") == source["model_name"]]
    if len(matches) != 1 or matches[0].get("digest") != source["model_digest"]:
        raise ValueError("model tag identity mismatch")
    show = _api("/api/show", json.dumps({"name": source["model_name"]}).encode("utf-8"))
    metadata = build_model_metadata_identity(source["model_name"], source["model_digest"], show)
    if metadata["canonical_digest"] != source["model_metadata_identity"]:
        raise ValueError("model metadata identity mismatch")
    return source


def verify_structural_successor_capability(
    request: dict[str, Any], source: dict[str, Any], inventory: dict[str, Any],
    projection: dict[str, Any],
) -> dict[str, Any]:
    """Exercise the production v3/v2 parsers using in-memory DEVELOPMENT fixtures.

    No object returned here is a scientific specification or real authority.
    Its synthetic treatment/spec digests exist only inside this function.
    """
    from .successor_context_projection import PROMPT_BUILDER_SCHEMA
    from .successor_runner import SuccessorRunner

    policy = frozen_successor_resource_policy()
    options = {
        **source["explicit_options"], "stream": False,
        "format_schema_digest": source["format_schema_digest"],
    }
    spec = {
        "schema_version": SUCCESSOR_SPEC_SCHEMA_V3,
        "artifact_classification": DEVELOPMENT_FIXTURE,
        "experiment_id": "synthetic_pre9_contract_capability",
        "experiment_version": "1.0.0", "task_role": "DEVELOPMENT_TEST",
        "roster_id": ROSTER_ID, "roster_digest": ROSTER_DIGEST,
        "roster_count": 58, "roster_order": request["roster_order"],
        "runtime_source_identity": request["runtime_source_identity"],
        "runtime_identity_manifest_digest": request["runtime_identity_manifest_digest"],
        "materialization_inventory": request["materialization_inventory"],
        "context_projection": request["context_projection"],
        "tokenizer": {"schema_version": SUCCESSOR_TOKENIZER_SCHEMA,
                      "identity": request["tokenizer_identity"]},
        "prompt_builder": request["prompt_builder"],
        "feature_identity_schema": request["feature_identity_schema"],
        "feature_program_grammar": {
            "schema_version": SUCCESSOR_GRAMMAR_SCHEMA,
            "identity": request["feature_program_grammar_identity"],
        },
        "materializer": request["materializer"],
        "model": {
            "name": source["model_name"], "digest": source["model_digest"],
            "runtime_tokenizer_identity": "synthetic_pre9_runtime_tokenizer",
            "generation_config_digest": canonical_digest(options),
            "generation_options": options,
        },
        "model_generation_semantics_identity": request["model_generation_semantics_identity"],
        "ollama_runtime_bundle_identity": request["ollama_runtime_bundle_identity"],
        "model_metadata_identity": request["model_metadata_identity"],
        "server_version": source["server_version"],
        "model_runtime_readiness_policy": {
            "schema_version": "vixana.v6.ollama-runtime-readiness-policy/1.0",
            "attestor_sha256": request["external_attestor_identity"],
            "max_age_seconds": 120,
        },
        "treatment_identity_digest": "",
        "evaluated_program_k": 8, "fit_attempt_max_per_task": 1,
        "arm2_cap_policy_identity": "1" * 64,
        "arm3_budget": {"logical_request_max": 6, "physical_send_max": 6,
                         "repair_request_max": 0},
        "context_budget_tokens": 6144,
        "worker": {
            "watchdog_timeout_seconds": policy.per_attempt_wall_seconds,
            "memory_ceiling_bytes": policy.memory_threshold_bytes,
            "input_materialization_ceiling_bytes": policy.max_input_materialization_bytes,
            "control_bundle_ceiling_bytes": policy.max_control_bundle_bytes,
            "worker_residual_ceiling_bytes": policy.max_cache_bytes,
            "model_artifact_ceiling_bytes": policy.max_artifact_bytes,
            "resource_policy_digest": policy.digest,
            "thread_environment": [list(pair) for pair in policy.thread_environment],
        },
        "model_request_timeout_seconds": 300.0,
        "isolation": request["isolation_policy"],
        "statistics": {name: str(index) * 64 for index, name in enumerate((
            "metric_scorer_identity", "effect_scale_identity",
            "task_effect_builder_identity", "evaluator_identity",
            "aggregation_identity", "missing_evidence_policy_identity",
            "multiplicity_rule_identity",
        ), 2)},
        "output_namespace_policy": {
            "schema_version": SUCCESSOR_OUTPUT_POLICY_SCHEMA, "generation": 1,
        },
    }
    if request["prompt_builder"]["schema_version"] != PROMPT_BUILDER_SCHEMA:
        raise ValueError("prompt builder capability schema mismatch")
    spec["treatment_identity_digest"] = treatment_digest(spec)
    parse_successor_spec(spec)
    required_spec_fields = (
        "model_generation_semantics_identity", "ollama_runtime_bundle_identity",
        "model_metadata_identity", "server_version", "model_runtime_readiness_policy",
        "worker", "model_request_timeout_seconds",
    )
    for field in required_spec_fields:
        missing = copy.deepcopy(spec)
        missing.pop(field)
        try:
            parse_successor_spec(missing)
        except ValueError:
            pass
        else:
            raise ValueError(f"successor spec v3 does not require {field}")
    spec_digest = canonical_digest(spec)
    task_by_id = {row["task_id"]: row for row in inventory["tasks"]}
    projection_by_id = {row["task_id"]: row for row in projection["tasks"]}
    admissible = [task_id for task_id in request["roster_order"]
                  if projection_by_id[task_id]["routing"] == "MODEL_ADMISSIBLE"]
    slots = build_request_slots(spec_digest, spec["experiment_id"], request["roster_order"], admissible)
    authority = {
        "schema_version": SUCCESSOR_AUTHORITY_SCHEMA_V2,
        "artifact_classification": DEVELOPMENT_FIXTURE,
        "authorization_id": "synthetic_pre9_authority",
        "experiment_id": spec["experiment_id"],
        "experiment_version": spec["experiment_version"],
        "experiment_specification_digest": spec_digest,
        "roster_id": ROSTER_ID, "roster_digest": ROSTER_DIGEST,
        "task_ids": request["roster_order"],
        "runtime_source_identity": request["runtime_source_identity"],
        "treatment_identity_digest": spec["treatment_identity_digest"],
        "resource_policy_digest": policy.digest,
        "planned_fits": [{
            "schema_version": "vixana.v6.planned-fit/1.0",
            "planned_fit_id": f"synthetic_fit_{task_id}", "task_id": task_id,
            "learner_id": "synthetic_logistic_regression",
            "adapter_contract_digest": "9" * 64,
            "task_manifest_digest": task_by_id[task_id]["task_manifest_digest"],
            "split_manifest_digest": task_by_id[task_id]["split_manifest_digest"],
            "estimator_configuration_digest": "c" * 64,
            "seed": 7, "retry_of_fit_id": None,
        } for task_id in request["roster_order"]],
        "logical_request_max": 6, "physical_send_max": 6,
        "repair_request_max": 0, "user_authorized": True,
        "planned_logical_model_requests": slots["logical"],
        "planned_physical_model_sends": slots["physical"],
        "repair_request_slots": [],
    }
    parse_successor_authority(authority)
    SuccessorRunner._verify_authority(spec, spec_digest, authority, inventory, projection_by_id)
    for field in (
        "planned_fits", "planned_logical_model_requests", "planned_physical_model_sends",
        "repair_request_slots", "experiment_specification_digest", "runtime_source_identity",
        "resource_policy_digest",
    ):
        missing = copy.deepcopy(authority)
        missing.pop(field)
        try:
            parse_successor_authority(missing)
        except ValueError:
            pass
        else:
            raise ValueError(f"successor authority v2 does not require {field}")
    wrong = copy.deepcopy(slots)
    wrong["physical"][0]["slot_id"] = "0" * 64
    try:
        validate_request_slots(wrong, spec_digest, spec["experiment_id"],
                               request["roster_order"], admissible)
    except ValueError:
        pass
    else:
        raise ValueError("count-equal wrong physical send slot was accepted")
    payload = {
        "schema_version": "vixana.v6.synthetic-successor-contract-capability/1.0",
        "spec_schema": spec["schema_version"],
        "authority_schema": authority["schema_version"],
        "synthetic_spec_digest": spec_digest,
        "synthetic_authority_digest": canonical_digest(authority),
        "planned_fit_count": len(authority["planned_fits"]),
        "logical_request_slot_count": len(slots["logical"]),
        "physical_send_slot_count": len(slots["physical"]),
        "repair_slot_count": len(slots["repair"]),
        "negative_spec_field_count": len(required_spec_fields),
        "negative_authority_field_count": 7,
        "wrong_set_rejected": True,
    }
    return {**payload, "canonical_digest": canonical_digest(payload)}
