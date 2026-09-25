"""Strict, prospective successor preflight contracts.

These schemas define future artifacts. Importing or parsing them never creates
an experiment, authorization, execution commitment, or scientific run.
"""

from __future__ import annotations

import math
import re
from typing import Any

from .canonical import canonical_digest
from .feature_identity import FEATURE_IDENTITY_SCHEMA
from .materialization import MATERIALIZER_IMPLEMENTATION_IDENTITY
from .successor_context_projection import PROMPT_BUILDER_SCHEMA, PROJECTION_SCHEMA
from .successor_isolation import SEARCH_ISOLATION_POLICY_SCHEMA


SUCCESSOR_SPEC_SCHEMA = "vixana.v6.successor-execution-spec/2.0"
SUCCESSOR_AUTHORITY_SCHEMA = "vixana.v6.successor-workload-authorization/1.0"
SUCCESSOR_SPEC_SCHEMA_V3 = "vixana.v6.successor-execution-spec/3.0"
SUCCESSOR_AUTHORITY_SCHEMA_V2 = "vixana.v6.successor-workload-authorization/2.0"
SUCCESSOR_INVENTORY_SCHEMA = "vixana.v6.n58-materialization-inventory/2.0"
SUCCESSOR_OUTPUT_POLICY_SCHEMA = "vixana.v6.successor-output-namespace/1.0"
SUCCESSOR_TOKENIZER_SCHEMA = "vixana.v6.tokenizer-identity/1.0"
SUCCESSOR_GRAMMAR_SCHEMA = "vixana.v6.feature-program-grammar/1.0"
DEVELOPMENT_FIXTURE = "DEVELOPMENT_TEST_FIXTURE"
QUALIFICATION_TEST_FIXTURE = "QUALIFICATION_TEST_FIXTURE"
FROZEN_SPEC = "FROZEN_SCIENTIFIC_SPEC"
FINAL_INVENTORY = "FINAL_SUCCESSOR_MATERIALIZATION"
FINAL_PROJECTION = "FINAL_SUCCESSOR_CONTEXT"
PROSPECTIVE_AUTHORITY = "PROSPECTIVE_SUCCESSOR_AUTHORITY"
ROSTER_ID = "TIER_C_BINARY_LOGLOSS_P2_ROSTER_V1"
ROSTER_DIGEST = "ebcbb066e52296640ad37502c6f0667f31877cc8febc4a7a7f23fdfe60c48b6b"
_DIGEST = re.compile(r"^[0-9a-f]{64}$")
_IDENTITY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")


def exact(value: object, keys: set[str], label: str) -> dict[str, Any]:
    if type(value) is not dict:
        raise ValueError(f"{label} must be an object")
    missing, extra = keys - value.keys(), value.keys() - keys
    if missing or extra:
        raise ValueError(f"{label} mandatory fields missing={sorted(missing)} unknown={sorted(extra)}")
    return value


def identity(value: object, label: str) -> str:
    if type(value) is not str or not _IDENTITY.fullmatch(value):
        raise ValueError(f"{label} must be an explicit safe identity")
    return value


def digest(value: object, label: str) -> str:
    if type(value) is not str or not _DIGEST.fullmatch(value):
        raise ValueError(f"{label} must be a lowercase SHA-256 digest")
    return value


def integer(value: object, label: str, *, minimum: int = 1) -> int:
    if type(value) is not int or value < minimum:
        raise ValueError(f"{label} must be an integer >= {minimum}")
    return value


def number(value: object, label: str, *, minimum: float = 0.0, maximum: float | None = None) -> float:
    if type(value) not in (int, float) or not math.isfinite(value) or value < minimum or (maximum is not None and value > maximum):
        raise ValueError(f"{label} outside finite allowed range")
    return float(value)


def choice(value: object, allowed: set[str], label: str) -> str:
    if type(value) is not str or value not in allowed:
        raise ValueError(f"{label} unknown value")
    return value


def ordered_tasks(value: object, label: str) -> tuple[int, ...]:
    if type(value) is not list or len(value) != 58:
        raise ValueError(f"{label} requires exactly 58 tasks")
    result = tuple(integer(item, label) for item in value)
    if len(set(result)) != 58:
        raise ValueError(f"{label} contains duplicate task identities")
    return result


def artifact_reference(value: object, label: str, schema: str) -> dict[str, Any]:
    item = exact(value, {"schema_version", "path", "canonical_digest", "raw_sha256"}, label)
    choice(item["schema_version"], {schema}, f"{label}.schema_version")
    if type(item["path"]) is not str or not item["path"]:
        raise ValueError(f"{label}.path required")
    digest(item["canonical_digest"], f"{label}.canonical_digest")
    digest(item["raw_sha256"], f"{label}.raw_sha256")
    return item


def treatment_digest(spec: dict[str, Any]) -> str:
    """Bind every frozen choice that can affect treatment generation or scoring."""
    keys = (
        "model", "tokenizer", "prompt_builder", "feature_program_grammar",
        "evaluated_program_k", "arm2_cap_policy_identity", "arm3_budget",
        "context_budget_tokens", "statistics",
    )
    if spec.get("schema_version") == SUCCESSOR_SPEC_SCHEMA_V3:
        keys += (
            "model_generation_semantics_identity", "ollama_runtime_bundle_identity",
            "model_metadata_identity", "server_version",
            "model_runtime_readiness_policy",
        )
    return canonical_digest({
        key: spec[key] for key in keys
    })


def parse_successor_spec(value: object) -> dict[str, Any]:
    fields = {
        "schema_version", "artifact_classification", "experiment_id", "experiment_version",
        "task_role", "roster_id", "roster_digest", "roster_count", "roster_order",
        "runtime_source_identity", "runtime_identity_manifest_digest",
        "materialization_inventory", "context_projection", "tokenizer", "prompt_builder",
        "feature_identity_schema", "feature_program_grammar", "materializer",
        "model", "treatment_identity_digest", "evaluated_program_k",
        "fit_attempt_max_per_task", "arm2_cap_policy_identity", "arm3_budget",
        "context_budget_tokens", "worker", "model_request_timeout_seconds",
        "isolation", "statistics", "output_namespace_policy",
    }
    if type(value) is not dict:
        raise ValueError("successor specification must be an object")
    if value.get("schema_version") not in {SUCCESSOR_SPEC_SCHEMA, SUCCESSOR_SPEC_SCHEMA_V3}:
        exact(value, fields, "successor specification")
    schema = choice(value.get("schema_version"), {SUCCESSOR_SPEC_SCHEMA, SUCCESSOR_SPEC_SCHEMA_V3}, "specification schema")
    if schema == SUCCESSOR_SPEC_SCHEMA_V3:
        fields |= {
            "model_generation_semantics_identity", "ollama_runtime_bundle_identity",
            "model_metadata_identity", "server_version", "model_runtime_readiness_policy",
        }
    spec = exact(value, fields, "successor specification")
    role = choice(spec["task_role"], {"LOCKED_EVALUATION", "DEVELOPMENT_TEST"}, "task_role")
    classification = FROZEN_SPEC if role == "LOCKED_EVALUATION" else DEVELOPMENT_FIXTURE
    choice(spec["artifact_classification"], {classification}, "specification classification")
    if role == "LOCKED_EVALUATION" and schema != SUCCESSOR_SPEC_SCHEMA_V3:
        raise ValueError("locked evaluation requires successor specification v3")
    identity(spec["experiment_id"], "experiment_id")
    identity(spec["experiment_version"], "experiment_version")
    choice(spec["roster_id"], {ROSTER_ID}, "roster_id")
    choice(spec["roster_digest"], {ROSTER_DIGEST}, "roster_digest")
    if integer(spec["roster_count"], "roster_count") != 58:
        raise ValueError("successor roster count must be 58")
    ordered_tasks(spec["roster_order"], "specification roster")
    digest(spec["runtime_source_identity"], "runtime_source_identity")
    digest(spec["runtime_identity_manifest_digest"], "runtime_identity_manifest_digest")
    if spec["runtime_source_identity"] != spec["runtime_identity_manifest_digest"]:
        raise ValueError("runtime manifest identity mismatch")
    artifact_reference(spec["materialization_inventory"], "materialization_inventory", SUCCESSOR_INVENTORY_SCHEMA)
    artifact_reference(spec["context_projection"], "context_projection", PROJECTION_SCHEMA)
    tokenizer = exact(spec["tokenizer"], {"schema_version", "identity"}, "tokenizer")
    choice(tokenizer["schema_version"], {SUCCESSOR_TOKENIZER_SCHEMA}, "tokenizer schema")
    digest(tokenizer["identity"], "tokenizer.identity")
    prompt = exact(spec["prompt_builder"], {"schema_version", "identity", "source_sha256s"}, "prompt_builder")
    choice(prompt["schema_version"], {PROMPT_BUILDER_SCHEMA}, "prompt_builder schema")
    source_files = exact(prompt["source_sha256s"], {
        "backend/automl/v6/successor_context_projection.py",
        "backend/automl/v6/agent_context.py",
        "backend/automl/v6/feature_identity.py",
        "backend/automl/v6/tier_c_campaign.py",
    }, "prompt_builder.source_sha256s")
    for key, source_digest in source_files.items():
        digest(source_digest, key)
    digest(prompt["identity"], "prompt_builder.identity")
    if prompt["identity"] != canonical_digest(source_files):
        raise ValueError("prompt builder source identity mismatch")
    choice(spec["feature_identity_schema"], {FEATURE_IDENTITY_SCHEMA}, "feature_identity_schema")
    grammar = exact(spec["feature_program_grammar"], {"schema_version", "identity"}, "feature_program_grammar")
    choice(grammar["schema_version"], {SUCCESSOR_GRAMMAR_SCHEMA}, "grammar schema")
    digest(grammar["identity"], "grammar.identity")
    materializer = exact(spec["materializer"], {"identity", "version", "source_sha256"}, "materializer")
    choice(materializer["identity"], {MATERIALIZER_IMPLEMENTATION_IDENTITY}, "materializer identity")
    identity(materializer["version"], "materializer.version")
    digest(materializer["source_sha256"], "materializer.source_sha256")
    model = exact(spec["model"], {
        "name", "digest", "runtime_tokenizer_identity",
        "generation_config_digest", "generation_options",
    }, "model")
    identity(model["name"], "model.name")
    digest(model["digest"], "model.digest")
    identity(model["runtime_tokenizer_identity"], "model.runtime_tokenizer_identity")
    digest(model["generation_config_digest"], "model.generation_config_digest")
    options = exact(model["generation_options"], {
        "num_ctx", "num_predict", "seed", "temperature", "top_p", "top_k",
        "stream", "format_schema_digest",
    }, "model.generation_options")
    integer(options["num_ctx"], "num_ctx")
    integer(options["num_predict"], "num_predict")
    integer(options["seed"], "model.seed", minimum=0)
    number(options["temperature"], "temperature", maximum=2.0)
    number(options["top_p"], "top_p", minimum=0.0, maximum=1.0)
    integer(options["top_k"], "top_k")
    if type(options["stream"]) is not bool or options["stream"]:
        raise ValueError("model stream must explicitly be false")
    digest(options["format_schema_digest"], "format_schema_digest")
    if model["generation_config_digest"] != canonical_digest(options):
        raise ValueError("model generation options identity mismatch")
    if schema == SUCCESSOR_SPEC_SCHEMA_V3:
        for name in (
            "model_generation_semantics_identity", "ollama_runtime_bundle_identity",
            "model_metadata_identity",
        ):
            digest(spec[name], name)
        identity(spec["server_version"], "server_version")
        policy = exact(spec["model_runtime_readiness_policy"], {
            "schema_version", "attestor_sha256", "max_age_seconds",
        }, "model runtime readiness policy")
        choice(policy["schema_version"], {"vixana.v6.ollama-runtime-readiness-policy/1.0"}, "readiness policy schema")
        digest(policy["attestor_sha256"], "attestor_sha256")
        age = integer(policy["max_age_seconds"], "readiness max age", minimum=1)
        if age > 120:
            raise ValueError("model runtime readiness maximum age exceeds 120 seconds")
    integer(spec["evaluated_program_k"], "evaluated_program_k")
    integer(spec["fit_attempt_max_per_task"], "fit_attempt_max_per_task")
    digest(spec["arm2_cap_policy_identity"], "arm2_cap_policy_identity")
    budget = exact(spec["arm3_budget"], {
        "logical_request_max", "physical_send_max", "repair_request_max",
    }, "arm3_budget")
    for name in budget:
        integer(budget[name], name, minimum=0)
    if budget["physical_send_max"] > budget["logical_request_max"] + budget["repair_request_max"]:
        raise ValueError("physical send maximum exceeds logical and repair requests")
    integer(spec["context_budget_tokens"], "context_budget_tokens")
    worker = exact(spec["worker"], {
        "watchdog_timeout_seconds", "memory_ceiling_bytes", "resource_policy_digest",
        "thread_environment", "input_materialization_ceiling_bytes",
        "control_bundle_ceiling_bytes", "worker_residual_ceiling_bytes",
        "model_artifact_ceiling_bytes",
    }, "worker")
    number(worker["watchdog_timeout_seconds"], "worker watchdog", minimum=0.001)
    integer(worker["memory_ceiling_bytes"], "memory ceiling")
    integer(worker["input_materialization_ceiling_bytes"], "input materialization ceiling")
    integer(worker["control_bundle_ceiling_bytes"], "control bundle ceiling")
    integer(worker["worker_residual_ceiling_bytes"], "worker residual ceiling")
    integer(worker["model_artifact_ceiling_bytes"], "model artifact ceiling")
    digest(worker["resource_policy_digest"], "resource policy")
    if type(worker["thread_environment"]) is not list:
        raise ValueError("thread environment must be explicit")
    names: set[str] = set()
    for pair in worker["thread_environment"]:
        if type(pair) is not list or len(pair) != 2:
            raise ValueError("invalid thread environment entry")
        name, setting = pair
        choice(name, {
            "OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS",
            "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS",
        }, "thread environment name")
        if name in names:
            raise ValueError("duplicate thread environment name")
        names.add(name)
        if type(setting) is not str or not setting.isascii() or not setting.isdigit() or not 1 <= int(setting) <= 256:
            raise ValueError("invalid thread environment value")
    number(spec["model_request_timeout_seconds"], "model request timeout", minimum=0.001)
    isolation = exact(spec["isolation"], {
        "policy_schema", "policy_source_sha256", "primitive_type",
    }, "isolation")
    choice(isolation["policy_schema"], {SEARCH_ISOLATION_POLICY_SCHEMA}, "isolation policy")
    digest(isolation["policy_source_sha256"], "isolation policy source")
    choice(isolation["primitive_type"], {"bubblewrap"}, "isolation primitive")
    statistics = exact(spec["statistics"], {
        "metric_scorer_identity", "effect_scale_identity",
        "task_effect_builder_identity", "evaluator_identity",
        "aggregation_identity", "missing_evidence_policy_identity",
        "multiplicity_rule_identity",
    }, "statistics")
    for name, value in statistics.items():
        digest(value, f"statistics.{name}")
    output = exact(spec["output_namespace_policy"], {
        "schema_version", "generation",
    }, "output_namespace_policy")
    choice(output["schema_version"], {SUCCESSOR_OUTPUT_POLICY_SCHEMA}, "output policy")
    integer(output["generation"], "output namespace generation")
    digest(spec["treatment_identity_digest"], "treatment identity")
    if spec["treatment_identity_digest"] != treatment_digest(spec):
        raise ValueError("treatment identity mismatch")
    return spec


def parse_successor_authority(value: object) -> dict[str, Any]:
    fields = {
        "schema_version", "artifact_classification", "authorization_id",
        "experiment_id", "experiment_version", "experiment_specification_digest",
        "roster_id", "roster_digest", "task_ids", "runtime_source_identity",
        "treatment_identity_digest", "resource_policy_digest", "planned_fits",
        "logical_request_max", "physical_send_max", "repair_request_max",
        "user_authorized",
    }
    if type(value) is not dict:
        raise ValueError("successor authorization must be an object")
    schema = choice(value.get("schema_version"), {SUCCESSOR_AUTHORITY_SCHEMA, SUCCESSOR_AUTHORITY_SCHEMA_V2}, "authority schema")
    if schema == SUCCESSOR_AUTHORITY_SCHEMA_V2:
        fields |= {"planned_logical_model_requests", "planned_physical_model_sends", "repair_request_slots"}
    authority = exact(value, fields, "successor authorization")
    choice(authority["artifact_classification"], {
        DEVELOPMENT_FIXTURE, PROSPECTIVE_AUTHORITY,
    }, "authority classification")
    for name in ("authorization_id", "experiment_id", "experiment_version"):
        identity(authority[name], f"authority.{name}")
    for name in (
        "experiment_specification_digest", "roster_digest", "runtime_source_identity",
        "treatment_identity_digest", "resource_policy_digest",
    ):
        digest(authority[name], f"authority.{name}")
    choice(authority["roster_id"], {ROSTER_ID}, "authority roster")
    ordered_tasks(authority["task_ids"], "authorized tasks")
    if type(authority["planned_fits"]) is not list or not authority["planned_fits"]:
        raise ValueError("authorized fits must be enumerated")
    fit_ids: set[str] = set()
    for fit in authority["planned_fits"]:
        fit = exact(fit, {
            "schema_version", "planned_fit_id", "task_id", "learner_id",
            "adapter_contract_digest", "task_manifest_digest", "split_manifest_digest",
            "estimator_configuration_digest", "seed", "retry_of_fit_id",
        }, "planned fit")
        choice(fit["schema_version"], {"vixana.v6.planned-fit/1.0"}, "planned fit schema")
        identity(fit["planned_fit_id"], "planned fit ID")
        integer(fit["task_id"], "planned fit task")
        identity(fit["learner_id"], "planned fit learner")
        for name in (
            "adapter_contract_digest", "task_manifest_digest",
            "split_manifest_digest", "estimator_configuration_digest",
        ):
            digest(fit[name], f"planned fit {name}")
        integer(fit["seed"], "planned fit seed", minimum=0)
        if fit["retry_of_fit_id"] is not None:
            identity(fit["retry_of_fit_id"], "retry fit ID")
            if fit["retry_of_fit_id"] == fit["planned_fit_id"]:
                raise ValueError("fit cannot retry itself")
        if fit["planned_fit_id"] in fit_ids:
            raise ValueError("duplicate planned fit identity")
        fit_ids.add(fit["planned_fit_id"])
    if any(fit["retry_of_fit_id"] not in fit_ids for fit in authority["planned_fits"] if fit["retry_of_fit_id"] is not None):
        raise ValueError("retry fit must reference an enumerated planned fit")
    for name in ("logical_request_max", "physical_send_max", "repair_request_max"):
        integer(authority[name], f"authority.{name}", minimum=0)
    if schema == SUCCESSOR_AUTHORITY_SCHEMA_V2:
        if authority["repair_request_max"] != 0 or authority["repair_request_slots"] != []:
            raise ValueError("repair request slots must be empty")
        from .successor_request_slots import SLOT_SCHEMA
        for field, kind in (
            ("planned_logical_model_requests", "LOGICAL_REQUEST"),
            ("planned_physical_model_sends", "PHYSICAL_SEND"),
        ):
            rows = authority[field]
            if type(rows) is not list:
                raise ValueError("exact request slots must be a list")
            seen: set[str] = set()
            for row in rows:
                slot = exact(row, {"schema_version", "experiment_specification_digest", "experiment_id", "task_id", "arm", "kind", "ordinal", "slot_id"}, field)
                choice(slot["schema_version"], {SLOT_SCHEMA}, "request slot schema")
                choice(slot["arm"], {"ARM3"}, "request slot arm")
                choice(slot["kind"], {kind}, "request slot kind")
                integer(slot["task_id"], "request slot task")
                integer(slot["ordinal"], "request slot ordinal")
                digest(slot["slot_id"], "request slot ID")
                digest(slot["experiment_specification_digest"], "request slot spec")
                if slot["slot_id"] in seen:
                    raise ValueError("duplicate request slot")
                seen.add(slot["slot_id"])
    if authority["user_authorized"] is not True:
        raise ValueError("successor authorization requires explicit user authority")
    return authority
