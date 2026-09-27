"""Strict PRE10 contract for a future frozen Tier-C scientific experiment.

This module defines contracts only. It neither prepares an experiment nor grants
execution authority. Historical Gate 6 and successor execution schemas are intact.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any

from .canonical import canonical_bytes, canonical_digest
from .sealed_artifact import require_no_symlink_components
from .successor_execution_contract import (
    SUCCESSOR_AUTHORITY_SCHEMA_V2, SUCCESSOR_SPEC_SCHEMA_V3,
)

SCIENTIFIC_SPEC_SCHEMA = "vixana.v6.final-scientific-experiment-specification/1.0"
FREEZE_RECORD_SCHEMA = "vixana.v6.s24c-scientific-freeze-record/1.0"
SCIENTIFIC_SPEC_SCHEMA_V2 = "vixana.v6.final-scientific-experiment-specification/2.0"
FREEZE_RECORD_SCHEMA_V2 = "vixana.v6.s24c-scientific-freeze-record/2.0"
SCIENTIFIC_SPEC_SCHEMA_V3 = "vixana.v6.final-scientific-experiment-specification/3.0"
FREEZE_RECORD_SCHEMA_V3 = "vixana.v6.s24c-scientific-freeze-record/3.0"
SCIENTIFIC_SPEC_SCHEMA_V4 = "vixana.v6.final-scientific-experiment-specification/4.0"
FREEZE_RECORD_SCHEMA_V4 = "vixana.v6.s24c-scientific-freeze-record/4.0"
SCIENTIFIC_SPEC_SCHEMA_V5 = "vixana.v6.final-scientific-experiment-specification/5.0"
FREEZE_RECORD_SCHEMA_V5 = "vixana.v6.s24c-scientific-freeze-record/5.0"
SCIENTIFIC_SPEC_SCHEMA_V6 = "vixana.v6.final-scientific-experiment-specification/6.0"
TREATMENT_PROJECTION_SCHEMA_V6 = "vixana.v6.scientific-treatment-projection/6.0"
FREEZE_RECORD_SCHEMA_V6 = "vixana.v6.s24c-scientific-freeze-record/6.0"
RUNTIME_MANIFEST_SCHEMA = "vixana.v6.runtime-source-identity-manifest/2.0"
QUALIFICATION_SCHEMA = "vixana.v6.final-successor-runtime-qualification/1.0"
QUALIFICATION_SCHEMA_V2 = "vixana.v6.final-successor-runtime-qualification/2.0"
QUALIFICATION_SCHEMA_V3 = "vixana.v6.final-successor-runtime-qualification/3.0"
QUALIFICATION_SCHEMA_V4 = "vixana.v6.final-successor-runtime-qualification/4.0"
QUALIFICATION_SCHEMA_V5 = "vixana.v6.final-successor-runtime-qualification/5.0"
QUALIFICATION_SCHEMA_V6 = "vixana.v6.final-successor-runtime-qualification/6.0"
REQUEST_SCHEMA = "vixana.v6.pre-registration-qualification-request/2.0"
RESULT_SCHEMA = "vixana.v6.pre-registration-qualification-result/2.0"
CONTEXT_SCHEMA = "vixana.v6.successor-context-projection/1.0"
INVENTORY_SCHEMA = "vixana.v6.n58-materialization-inventory/2.0"
RESOURCE_SCHEMA = "vixana.v6.successor-prospective-resource-binding/1.0"
FEATURE_ATTESTATION_SCHEMA = "vixana.v6.q1_r15-feature-identity-attestation/1.0"
GENERATION_SCHEMA = "vixana.v6.model-generation-semantics/1.0"
ROSTER_SCHEMA = "vixana.v6.tier-c-roster/2.0"
DIGEST_LENGTH = 64

# Exact versioned grammar. Values are checked below; these trees prevent
# unknown-field smuggling at every nesting level.
REF = {"schema_version": str, "path": str, "canonical_digest": str, "raw_sha256": str}
ENTRY = {"task_id": int, "snapshot_manifest_digest": str, "task_manifest_digest": str,
         "role_assignment_digest": str, "split_manifest_digest": str, "source_arff_sha256": str}
SPEC_FIELDS = {
    "schema_version": str, "artifact_classification": str,
    "experiment": {"experiment_id": str, "tier": str, "domain": str, "protocol_version": str,
                   "primary_comparison_id": str},
    "population": {"roster_id": str, "roster_digest": str, "roster_artifact": REF,
                   "ordered_task_ids": [int],
                   "planned_task_count": int},
    "custody": {"source_kind": str, "split_protocol_id": str, "outer_repeat": int,
                "outer_fold": int, "inner_train_fraction": float, "inner_test_fraction": float,
                "inner_split_method": str, "inner_seed": int, "entries": [ENTRY]},
    "arms": {"control_arm_identity": str, "treatment_arm_identity": str,
             "primary_comparison": str},
    "lifecycle": {"stages": [str], "promotion_forbidden_inventions": [str]},
    "search": {"evaluated_program_k": int, "logical_request_max": int,
               "physical_send_max": int, "repair_request_max": int, "context_budget_tokens": int,
               "unused_authority_nontransferable": bool, "authority_nonreclaimable_after_send": bool},
    "routing": {"context_projection": REF, "routing_identity": str,
                "model_admissible_task_ids": [int], "context_fallback_task_ids": [int],
                "prompt_payload_graph_identity": str},
    "feature_identity": {"schema_version": str, "attestation": REF,
                         "tasks_checked": int, "features_checked": int,
                         "collision_counts": {"source": int, "display": int, "execution": int,
                                              "storage": int, "ambiguous_reference": int}},
    "model": {"name": str, "digest": str, "metadata_identity": str,
              "runtime_bundle_identity": str, "server_version": str,
              "external_attestor_identity": str, "readiness_policy_identity": str,
              "generation_semantics_schema": str, "generation_semantics_identity": str,
              "generation_semantics_artifact": REF,
              "generation_options": {"seed": int, "num_ctx": int, "num_predict": int,
                                     "temperature": float, "top_p": float, "top_k": int,
                                     "stream": bool, "format_schema_digest": str},
              "identity_bound_omitted_behavior_count": int, "unbound_behaviors": [str]},
    "fallback": {"arm2": str, "arm3": [str], "operational_failure": str,
                 "feature_collision": str, "unknown_reference": str},
    "materialization": {"inventory": REF, "classification": str,
                        "parity_attestation_inventory_digest": str,
                        "parity_checker_identity": str, "source_kind": str,
                        "execution_representation": str, "materializer_identity": str},
    "pre_registration": {"request": REF, "result": REF, "result_status": str},
    "runtime": {"source_manifest_schema": str, "source_identity": str,
                "source_file_count": int, "qualification": REF},
    "contracts": {"execution_spec_schema": str, "authorization_schema": str},
    "resource": {"binding": REF, "worker_policy_digest": str,
                 "input_materialization_ceiling_bytes": int, "control_bundle_ceiling_bytes": int,
                 "worker_residual_ceiling_bytes": int, "model_artifact_ceiling_bytes": int,
                 "worker_memory_ceiling_bytes": int, "worker_watchdog_seconds": float,
                 "model_request_timeout_seconds": float},
    "statistics": {"statistical_plan_digest": str, "evaluator": str,
                   "evaluator_version": str, "evaluator_identity": str,
                   "aggregation": str, "aggregation_identity": str,
                   "effect_scale": str, "effect_scale_identity": str,
                   "null_direction": str, "alternative": str, "null_threshold": float,
                   "alpha": float, "practical_threshold": float, "power": float,
                   "planning_standard_deviation": float, "planning_target_effect": float,
                   "planned_n": int, "metric_scorer_identity": str,
                   "task_effect_builder_identity": str,
                   "aggregation_implementation_identity": str, "power_planner_identity": str},
    "missingness": {"missing_preregistered_task": str, "complete_case_rescue": str,
                    "n57_rescue": str, "zero_between_task_variance": str,
                    "alternate_confirmatory_test": str},
}
FREEZE_FIELDS = {
    "schema_version": str, "artifact_classification": str, "experiment_id": str,
    "scientific_specification": REF, "treatment_digest": str,
    "runtime_source_identity": str, "runtime_qualification": REF,
    "pre_registration_request": REF, "pre_registration_result": REF,
    "freeze_timestamp_utc": str, "historical_transition_chain": [{"step_id": str,
        "canonical_digest": str, "raw_sha256": str}],
    "s24c_frozen": bool, "real_workload_authorization_created": bool,
    "scientific_execution_commitment_created": bool, "canary_started": bool,
    "confirmatory_execution_started": bool,
}

FIELD_CLASSIFICATIONS = {
    "schema_version": "EXECUTION_CONTRACT_BINDING",
    "artifact_classification": "OPERATIONAL_NON_TREATMENT",
    "experiment": "SCIENTIFIC_TREATMENT", "population": "SCIENTIFIC_POPULATION",
    "custody": "SCIENTIFIC_POPULATION", "arms": "SCIENTIFIC_TREATMENT",
    "lifecycle": "SCIENTIFIC_TREATMENT", "search": "SCIENTIFIC_TREATMENT",
    "routing": "SCIENTIFIC_TREATMENT", "feature_identity": "SCIENTIFIC_TREATMENT",
    "model": "SCIENTIFIC_TREATMENT", "fallback": "SCIENTIFIC_TREATMENT",
    "materialization": "EVIDENCE_BINDING", "pre_registration": "EVIDENCE_BINDING",
    "runtime": "QUALIFIED_RUNTIME_BINDING", "contracts": "EXECUTION_CONTRACT_BINDING",
    "resource": "EXECUTION_CONTRACT_BINDING", "statistics": "SCIENTIFIC_EVALUATION",
    "missingness": "SCIENTIFIC_EVALUATION",
}


def scientific_field_classifications() -> dict[str, str]:
    """Return an exhaustive classification for each leaf of the schema."""
    rows: dict[str, str] = {}

    def walk(schema: Any, path: str, category: str) -> None:
        if isinstance(schema, dict):
            for key, child in schema.items():
                walk(child, f"{path}.{key}" if path else key, category)
        elif isinstance(schema, list):
            walk(schema[0], f"{path}[]", category)
        else:
            rows[path] = category

    if set(FIELD_CLASSIFICATIONS) != set(SPEC_FIELDS):
        raise ValueError("field classification incomplete")
    for section, schema in SPEC_FIELDS.items():
        walk(schema, section, FIELD_CLASSIFICATIONS[section])
    return rows


def _exact_tree(value: Any, schema: Any, path: str) -> None:
    if isinstance(schema, dict):
        if type(value) is not dict:
            raise ValueError(f"{path}: expected object")
        if value.keys() != schema.keys():
            raise ValueError(f"{path}: missing={sorted(schema.keys() - value.keys())} unknown={sorted(value.keys() - schema.keys())}")
        for key, child in schema.items():
            _exact_tree(value[key], child, f"{path}.{key}")
    elif isinstance(schema, list):
        if type(value) is not list:
            raise ValueError(f"{path}: expected array")
        for i, item in enumerate(value):
            _exact_tree(item, schema[0], f"{path}[{i}]")
    elif schema is float:
        if type(value) not in (int, float):
            raise ValueError(f"{path}: expected finite number")
        import math
        if not math.isfinite(value):
            raise ValueError(f"{path}: expected finite number")
    elif type(value) is not schema:
        raise ValueError(f"{path}: expected {schema.__name__}")


def _equals(actual: Any, expected: Any, label: str) -> None:
    if actual != expected:
        raise ValueError(f"{label}: expected {expected!r}")


def _digest(value: str, label: str) -> None:
    if len(value) != DIGEST_LENGTH or any(c not in "0123456789abcdef" for c in value):
        raise ValueError(f"{label}: expected lowercase SHA-256")


def _identity(value: str, label: str) -> None:
    if not value or len(value) > 128 or any(not (c.isascii() and (c.isalnum() or c in "_.:-")) for c in value) or not value[0].isalnum():
        raise ValueError(f"{label}: invalid stable identity")
    if "latest" in value.lower():
        raise ValueError(f"{label}: mutable latest identity")


def _ref(value: dict, schema: str, label: str) -> None:
    _equals(value["schema_version"], schema, f"{label}.schema_version")
    for name in ("canonical_digest", "raw_sha256"):
        _digest(value[name], f"{label}.{name}")
    path = PurePosixPath(value["path"])
    if (path.is_absolute() or not path.parts or any(p in ("..", ".") for p in path.parts)
            or "latest" in value["path"].lower() or "\\" in value["path"]
            or str(path) != value["path"]):
        raise ValueError(f"{label}: unsafe/mutable path")


def _payload_digest(value: dict[str, Any]) -> str:
    """Existing sealed artifacts sometimes embed their own canonical digest."""
    if "canonical_digest" in value:
        payload = {key: item for key, item in value.items() if key != "canonical_digest"}
        actual = canonical_digest(payload)
        if value["canonical_digest"] != actual:
            raise ValueError("embedded artifact canonical digest mismatch")
        return actual
    return canonical_digest(value)


def read_scientific_reference(root: Path, reference: object, *, limit: int = 32 * 1024 * 1024) -> dict[str, Any]:
    """Read a digest-bound artifact from a confined root, rejecting path swaps."""
    _exact_tree(reference, REF, "scientific artifact reference")
    ref = reference
    _ref(ref, ref["schema_version"], "scientific artifact reference")
    base = Path(root).resolve(strict=True)
    path = base / ref["path"]
    require_no_symlink_components(path)
    actual = path.resolve(strict=True)
    if not actual.is_relative_to(base) or not actual.is_file():
        raise ValueError("scientific artifact escapes trusted root")
    with actual.open("rb") as handle:
        raw = handle.read(limit + 1)
    if len(raw) > limit or hashlib.sha256(raw).hexdigest() != ref["raw_sha256"]:
        raise ValueError("scientific artifact raw identity mismatch")
    obj = json.loads(raw, object_pairs_hook=_json_pairs, parse_constant=_reject_constant)
    if type(obj) is not dict or obj.get("schema_version") != ref["schema_version"] or _payload_digest(obj) != ref["canonical_digest"]:
        raise ValueError("scientific artifact canonical/schema identity mismatch")
    return obj


def _json_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f"duplicate JSON key: {key}")
        out[key] = value
    return out


def _reject_constant(value: str) -> None:
    raise ValueError(f"nonfinite JSON constant: {value}")


def parse_scientific_spec_json(raw: bytes | str) -> dict[str, Any]:
    value = json.loads(raw, object_pairs_hook=_json_pairs, parse_constant=_reject_constant)
    return parse_scientific_spec(value)


def parse_scientific_spec(value: object) -> dict[str, Any]:
    return _parse_scientific_spec_version(value, SCIENTIFIC_SPEC_SCHEMA, QUALIFICATION_SCHEMA)


def parse_scientific_spec_v2(value: object) -> dict[str, Any]:
    return _parse_scientific_spec_version(value, SCIENTIFIC_SPEC_SCHEMA_V2, QUALIFICATION_SCHEMA_V2)


def parse_scientific_spec_v3(value: object) -> dict[str, Any]:
    return _parse_scientific_spec_version(value, SCIENTIFIC_SPEC_SCHEMA_V3, QUALIFICATION_SCHEMA_V3)


def parse_scientific_spec_v4(value: object) -> dict[str, Any]:
    return _parse_scientific_spec_version(value, SCIENTIFIC_SPEC_SCHEMA_V4, QUALIFICATION_SCHEMA_V4)


def parse_scientific_spec_v5(value: object) -> dict[str, Any]:
    return _parse_scientific_spec_version(value, SCIENTIFIC_SPEC_SCHEMA_V5, QUALIFICATION_SCHEMA_V5)


def parse_scientific_spec_v5_json(raw: bytes | str) -> dict[str, Any]:
    return parse_scientific_spec_v5(json.loads(raw, object_pairs_hook=_json_pairs, parse_constant=_reject_constant))


def parse_scientific_spec_v6(value: object) -> dict[str, Any]:
    return _parse_scientific_spec_version(value, SCIENTIFIC_SPEC_SCHEMA_V6, QUALIFICATION_SCHEMA_V6)


def parse_scientific_spec_v6_json(raw: bytes | str) -> dict[str, Any]:
    return parse_scientific_spec_v6(json.loads(raw, object_pairs_hook=_json_pairs, parse_constant=_reject_constant))


def parse_scientific_spec_v4_json(raw: bytes | str) -> dict[str, Any]:
    return parse_scientific_spec_v4(json.loads(raw, object_pairs_hook=_json_pairs, parse_constant=_reject_constant))


def parse_scientific_spec_v3_json(raw: bytes | str) -> dict[str, Any]:
    return parse_scientific_spec_v3(json.loads(raw, object_pairs_hook=_json_pairs, parse_constant=_reject_constant))


def parse_scientific_spec_v2_json(raw: bytes | str) -> dict[str, Any]:
    return parse_scientific_spec_v2(json.loads(raw, object_pairs_hook=_json_pairs, parse_constant=_reject_constant))


def _parse_scientific_spec_version(value: object, schema: str, qualification_schema: str) -> dict[str, Any]:
    _exact_tree(value, SPEC_FIELDS, "scientific specification")
    s = value
    _equals(s["schema_version"], schema, "scientific schema")
    if s["artifact_classification"] not in {"DEVELOPMENT_TEST", "FROZEN_SCIENTIFIC_SPEC"}:
        raise ValueError("scientific artifact classification")
    e, p, c, a = (s[k] for k in ("experiment", "population", "custody", "arms"))
    for label in ("experiment_id", "protocol_version", "primary_comparison_id"):
        _identity(e[label], label)
    _equals(e["tier"], "TIER_C", "tier")
    _equals(e["domain"], "CONFIRMATORY_SUCCESSOR", "domain")
    _equals(e["primary_comparison_id"], "ARM3_MINUS_ARM2", "comparison identity")
    _identity(p["roster_id"], "roster ID")
    _digest(p["roster_digest"], "roster digest")
    _ref(p["roster_artifact"], ROSTER_SCHEMA, "roster artifact")
    _equals(p["roster_artifact"]["canonical_digest"], p["roster_digest"], "roster artifact identity")
    order = p["ordered_task_ids"]
    if not order or any(t <= 0 for t in order) or len(order) != len(set(order)) or p["planned_task_count"] != len(order):
        raise ValueError("population count/order mismatch")
    if s["artifact_classification"] == "FROZEN_SCIENTIFIC_SPEC" and len(order) != 58:
        raise ValueError("final Tier-C population must have 58 tasks")
    _equals(c["source_kind"], "CUSTODY_ARFF", "custody source")
    _equals(c["split_protocol_id"], "TIER_C_NESTED_OPENML_SPLIT_V1", "split protocol")
    for key, expected in (("outer_repeat", 0), ("outer_fold", 0), ("inner_train_fraction", 0.8),
                          ("inner_test_fraction", 0.2), ("inner_split_method", "HASH"), ("inner_seed", 20260917)):
        _equals(c[key], expected, f"custody.{key}")
    if [row["task_id"] for row in c["entries"]] != order:
        raise ValueError("custody task ordering differs from roster")
    for row in c["entries"]:
        for key in ENTRY.keys() - {"task_id"}:
            _digest(row[key], f"custody.{key}")
    _equals(a["control_arm_identity"], "CPU_PLUS_DETERMINISTIC_TYPED_FEATURE_SEARCH", "control arm")
    _equals(a["treatment_arm_identity"], "CPU_PLUS_BOUNDED_MODEL_AUTHORED_FEATURE_SEARCH", "treatment arm")
    _equals(a["primary_comparison"], e["primary_comparison_id"], "primary comparison")
    life = s["lifecycle"]
    _equals(life["stages"], ["SEARCH", "FROZEN_SHORTLIST", "PROMOTION", "RECIPE",
                            "LOCKED_REFIT_SEARCH_PLUS_PROMOTION", "FROZEN_ARTIFACT", "TERMINAL_REPORTING"], "lifecycle stages")
    _equals(life["promotion_forbidden_inventions"], ["CANDIDATES", "FEATURES", "TUNING", "MODEL_REQUESTS"], "promotion rule")
    search = s["search"]
    if (search["evaluated_program_k"] <= 0 or search["logical_request_max"] < 0
            or search["physical_send_max"] < 0 or search["repair_request_max"] < 0
            or search["physical_send_max"] > search["logical_request_max"] + search["repair_request_max"]
            or search["context_budget_tokens"] <= 0):
        raise ValueError("invalid search budget")
    for key in ("unused_authority_nontransferable", "authority_nonreclaimable_after_send"):
        _equals(search[key], True, f"search.{key}")
    routing = s["routing"]
    _ref(routing["context_projection"], CONTEXT_SCHEMA, "context")
    for key in ("routing_identity", "prompt_payload_graph_identity"):
        _digest(routing[key], f"routing.{key}")
    if (len(set(routing["model_admissible_task_ids"])) != len(routing["model_admissible_task_ids"])
            or len(set(routing["context_fallback_task_ids"])) != len(routing["context_fallback_task_ids"])
            or set(routing["model_admissible_task_ids"]) & set(routing["context_fallback_task_ids"])
            or set(routing["model_admissible_task_ids"]) | set(routing["context_fallback_task_ids"]) != set(order)
            or any(t <= 0 for t in routing["model_admissible_task_ids"] + routing["context_fallback_task_ids"])):
        raise ValueError("routing does not partition roster")
    feature = s["feature_identity"]
    _equals(feature["schema_version"], "vixana.v6.feature-identity/1.0", "feature schema")
    if not re.fullmatch(r"vixana\.v6\.(?:q1_r[0-9]+(?:_r[0-9]+)?|q1-r[0-9]+)-feature-identity-attestation/1\.0",
                        feature["attestation"]["schema_version"]):
        raise ValueError("feature attestation schema")
    _ref(feature["attestation"], feature["attestation"]["schema_version"], "feature attestation")
    if feature["tasks_checked"] != len(order) or feature["features_checked"] <= 0 or any(v != 0 for v in feature["collision_counts"].values()):
        raise ValueError("feature identity attestation counts")
    model = s["model"]
    _identity(model["name"], "model name")
    _identity(model["server_version"], "server version")
    for key in ("digest", "metadata_identity", "runtime_bundle_identity", "external_attestor_identity",
                "readiness_policy_identity", "generation_semantics_identity"):
        _digest(model[key], f"model.{key}")
    _equals(model["generation_semantics_schema"], GENERATION_SCHEMA, "generation schema")
    _ref(model["generation_semantics_artifact"], GENERATION_SCHEMA, "generation semantics artifact")
    _equals(model["generation_semantics_artifact"]["canonical_digest"],
            model["generation_semantics_identity"], "generation semantics artifact identity")
    opts = model["generation_options"]
    if (opts["seed"] < 0 or opts["num_ctx"] <= 0 or opts["num_predict"] <= 0 or opts["top_k"] <= 0
            or not 0 <= opts["temperature"] <= 2 or not 0 < opts["top_p"] <= 1):
        raise ValueError("invalid model generation options")
    _equals(opts["stream"], False, "model stream")
    _digest(opts["format_schema_digest"], "structured format")
    if model["identity_bound_omitted_behavior_count"] != 22 or model["unbound_behaviors"]:
        raise ValueError("unbound generation behavior")
    fallback = s["fallback"]
    _equals(fallback, {"arm2": "DETERMINISTIC_CAP", "arm3": ["FALLBACK_MODEL_CONTEXT_BUDGET",
                 "FALLBACK_MODEL_VALID_YIELD"], "operational_failure": "STOP_NOT_SCIENTIFIC_FALLBACK",
                 "feature_collision": "STOP_REVIEW", "unknown_reference": "INVALIDATE_BEFORE_AST"}, "fallback semantics")
    mat = s["materialization"]
    _ref(mat["inventory"], INVENTORY_SCHEMA, "materialization inventory")
    for key, expected in (("classification", "FINAL_SUCCESSOR_MATERIALIZATION"),
                          ("source_kind", "CUSTODY_ARFF"), ("execution_representation", "DERIVED_ARROW"),
                          ("materializer_identity", "vixana.v6.materializer.arrow_ipc/1.0")):
        _equals(mat[key], expected, f"materialization.{key}")
    for key in ("parity_attestation_inventory_digest", "parity_checker_identity"):
        _digest(mat[key], f"materialization.{key}")
    reg = s["pre_registration"]
    _ref(reg["request"], REQUEST_SCHEMA, "pre-registration request")
    _ref(reg["result"], RESULT_SCHEMA, "pre-registration result")
    _equals(reg["result_status"], "READ_ONLY_VALIDATION_PASS", "pre-registration result")
    runtime = s["runtime"]
    _equals(runtime["source_manifest_schema"], RUNTIME_MANIFEST_SCHEMA, "runtime manifest")
    _digest(runtime["source_identity"], "runtime source")
    if runtime["source_file_count"] <= 0:
        raise ValueError("runtime file count")
    _ref(runtime["qualification"], qualification_schema, "runtime qualification")
    contracts = s["contracts"]
    _equals(contracts["execution_spec_schema"], SUCCESSOR_SPEC_SCHEMA_V3, "execution schema")
    _equals(contracts["authorization_schema"], SUCCESSOR_AUTHORITY_SCHEMA_V2, "authorization schema")
    resource = s["resource"]
    _ref(resource["binding"], RESOURCE_SCHEMA, "resource binding")
    _digest(resource["worker_policy_digest"], "worker resource policy")
    if any(resource[k] <= 0 for k in resource if k.endswith("_bytes") or k.endswith("_seconds")):
        raise ValueError("resource ceiling must be positive")
    stats = s["statistics"]
    for key in stats.keys() & {"statistical_plan_digest", "evaluator_identity", "aggregation_identity",
                                "effect_scale_identity", "metric_scorer_identity", "task_effect_builder_identity",
                                "aggregation_implementation_identity", "power_planner_identity"}:
        _digest(stats[key], f"statistics.{key}")
    for key, expected in (("evaluator", "PAIRED_TASK_MEAN_T"), ("aggregation", "UNWEIGHTED_TASK_MEAN"),
                          ("effect_scale", "SYMMETRIC_RELATIVE_EFFECT/v1"),
                          ("null_direction", "MEAN_TASK_EFFECT_LE_ZERO"),
                          ("alternative", "ONE_SIDED_SUPERIORITY"), ("null_threshold", 0.0)):
        _equals(stats[key], expected, f"statistics.{key}")
    _identity(stats["evaluator_version"], "evaluator version")
    if (not 0 < stats["alpha"] < 1 or not 0 < stats["power"] < 1
            or stats["practical_threshold"] <= 0 or stats["planning_standard_deviation"] <= 0
            or stats["planning_target_effect"] <= 0 or stats["planned_n"] != len(order)):
        raise ValueError("statistical planning/count mismatch")
    _equals(s["missingness"], {"missing_preregistered_task": "INCOMPLETE",
            "complete_case_rescue": "FORBIDDEN", "n57_rescue": "FORBIDDEN",
            "zero_between_task_variance": "METHOD_ASSUMPTIONS_UNSATISFIED",
            "alternate_confirmatory_test": "FORBIDDEN"}, "missingness rules")
    return s


def scientific_spec_digest(value: object) -> str:
    return canonical_digest(parse_scientific_spec(value))


def scientific_spec_digest_v2(value: object) -> str:
    return canonical_digest(parse_scientific_spec_v2(value))


def scientific_spec_digest_v3(value: object) -> str:
    return canonical_digest(parse_scientific_spec_v3(value))


def scientific_spec_digest_v4(value: object) -> str:
    return canonical_digest(parse_scientific_spec_v4(value))


def scientific_spec_digest_v5(value: object) -> str:
    return canonical_digest(parse_scientific_spec_v5(value))


def scientific_spec_bytes(value: object) -> bytes:
    return canonical_bytes(parse_scientific_spec(value))


def scientific_spec_bytes_v6(value: object) -> bytes:
    return canonical_bytes(parse_scientific_spec_v6(value))


def scientific_treatment_digest(value: object) -> str:
    """Bind all treatment-defining fields of a validated specification.

    The complete validated scientific specification is the treatment projection.
    This intentionally binds population/evaluation/qualified runtime as well,
    making omissions impossible and matching the future freeze's exact identity.
    """
    return scientific_spec_digest(value)


def scientific_treatment_digest_v2(value: object) -> str:
    """The complete validated V2 specification remains the treatment identity."""
    return scientific_spec_digest_v2(value)


def scientific_treatment_digest_v3(value: object) -> str:
    return scientific_spec_digest_v3(value)


def scientific_treatment_digest_v4(value: object) -> str:
    return scientific_spec_digest_v4(value)


def scientific_treatment_digest_v5(value: object) -> str:
    return scientific_spec_digest_v5(value)


def scientific_spec_digest_v6(value: object) -> str:
    return canonical_digest(parse_scientific_spec_v6(value))


def scientific_treatment_projection_v6(value: object) -> dict[str, Any]:
    """Extract an explicit canonical scientific-behavior projection from a V6 specification.

    This projection strips execution governance, runtime qualifications, resource
    bounds, evidence file paths, and packaging metadata, preserving all and only
    parameters that determine the scientific treatment, population, search, model,
    and evaluation semantics.
    """
    if isinstance(value, (bytes, str)):
        s = json.loads(value, object_pairs_hook=_json_pairs, parse_constant=_reject_constant)
    elif isinstance(value, dict):
        s = value
    else:
        raise ValueError("expected dict, bytes, or str")

    required_sections = (
        "experiment", "population", "custody", "arms", "lifecycle",
        "search", "routing", "feature_identity", "model", "fallback",
        "statistics", "missingness",
    )
    for sec in required_sections:
        if sec not in s or not isinstance(s[sec], dict):
            raise ValueError(f"scientific treatment projection missing section: {sec}")

    return {
        "schema_version": TREATMENT_PROJECTION_SCHEMA_V6,
        "artifact_classification": "SCIENTIFIC_TREATMENT_PROJECTION",
        "experiment": {
            "experiment_id": s["experiment"]["experiment_id"],
            "tier": s["experiment"]["tier"],
            "domain": s["experiment"]["domain"],
            "protocol_version": s["experiment"]["protocol_version"],
            "primary_comparison_id": s["experiment"]["primary_comparison_id"],
        },
        "population": {
            "roster_id": s["population"]["roster_id"],
            "roster_digest": s["population"]["roster_digest"],
            "ordered_task_ids": list(s["population"]["ordered_task_ids"]),
            "planned_task_count": s["population"]["planned_task_count"],
        },
        "custody": {
            "source_kind": s["custody"]["source_kind"],
            "split_protocol_id": s["custody"]["split_protocol_id"],
            "outer_repeat": s["custody"]["outer_repeat"],
            "outer_fold": s["custody"]["outer_fold"],
            "inner_train_fraction": s["custody"]["inner_train_fraction"],
            "inner_test_fraction": s["custody"]["inner_test_fraction"],
            "inner_split_method": s["custody"]["inner_split_method"],
            "inner_seed": s["custody"]["inner_seed"],
            "entries": [
                {
                    "task_id": e["task_id"],
                    "snapshot_manifest_digest": e["snapshot_manifest_digest"],
                    "task_manifest_digest": e["task_manifest_digest"],
                    "role_assignment_digest": e["role_assignment_digest"],
                    "split_manifest_digest": e["split_manifest_digest"],
                    "source_arff_sha256": e["source_arff_sha256"],
                }
                for e in s["custody"].get("entries", [])
            ],
        },
        "arms": {
            "control_arm_identity": s["arms"]["control_arm_identity"],
            "treatment_arm_identity": s["arms"]["treatment_arm_identity"],
            "primary_comparison": s["arms"]["primary_comparison"],
        },
        "lifecycle": {
            "stages": list(s["lifecycle"]["stages"]),
            "promotion_forbidden_inventions": list(s["lifecycle"]["promotion_forbidden_inventions"]),
        },
        "search": {
            "evaluated_program_k": s["search"]["evaluated_program_k"],
            "logical_request_max": s["search"]["logical_request_max"],
            "physical_send_max": s["search"]["physical_send_max"],
            "repair_request_max": s["search"]["repair_request_max"],
            "context_budget_tokens": s["search"]["context_budget_tokens"],
            "unused_authority_nontransferable": s["search"]["unused_authority_nontransferable"],
            "authority_nonreclaimable_after_send": s["search"]["authority_nonreclaimable_after_send"],
        },
        "routing": {
            "routing_identity": s["routing"]["routing_identity"],
            "model_admissible_task_ids": list(s["routing"]["model_admissible_task_ids"]),
            "context_fallback_task_ids": list(s["routing"]["context_fallback_task_ids"]),
            "prompt_payload_graph_identity": s["routing"]["prompt_payload_graph_identity"],
        },
        "feature_identity": {
            "tasks_checked": s["feature_identity"]["tasks_checked"],
            "features_checked": s["feature_identity"]["features_checked"],
            "collision_counts": {
                "source": s["feature_identity"]["collision_counts"]["source"],
                "display": s["feature_identity"]["collision_counts"]["display"],
                "execution": s["feature_identity"]["collision_counts"]["execution"],
                "storage": s["feature_identity"]["collision_counts"]["storage"],
                "ambiguous_reference": s["feature_identity"]["collision_counts"]["ambiguous_reference"],
            },
        },
        "model": {
            "name": s["model"]["name"],
            "digest": s["model"]["digest"],
            "metadata_identity": s["model"]["metadata_identity"],
            "runtime_bundle_identity": s["model"]["runtime_bundle_identity"],
            "server_version": s["model"]["server_version"],
            "external_attestor_identity": s["model"]["external_attestor_identity"],
            "readiness_policy_identity": s["model"]["readiness_policy_identity"],
            "generation_semantics_schema": s["model"]["generation_semantics_schema"],
            "generation_semantics_identity": s["model"]["generation_semantics_identity"],
            "generation_options": {
                "seed": s["model"]["generation_options"]["seed"],
                "num_ctx": s["model"]["generation_options"]["num_ctx"],
                "num_predict": s["model"]["generation_options"]["num_predict"],
                "temperature": s["model"]["generation_options"]["temperature"],
                "top_p": s["model"]["generation_options"]["top_p"],
                "top_k": s["model"]["generation_options"]["top_k"],
                "stream": s["model"]["generation_options"]["stream"],
                "format_schema_digest": s["model"]["generation_options"]["format_schema_digest"],
            },
            "identity_bound_omitted_behavior_count": s["model"]["identity_bound_omitted_behavior_count"],
            "unbound_behaviors": list(s["model"].get("unbound_behaviors", [])),
        },
        "fallback": {
            "arm2": s["fallback"]["arm2"],
            "arm3": list(s["fallback"]["arm3"]),
            "operational_failure": s["fallback"]["operational_failure"],
            "feature_collision": s["fallback"]["feature_collision"],
            "unknown_reference": s["fallback"]["unknown_reference"],
        },
        "statistics": {
            "statistical_plan_digest": s["statistics"]["statistical_plan_digest"],
            "evaluator": s["statistics"]["evaluator"],
            "evaluator_version": s["statistics"]["evaluator_version"],
            "evaluator_identity": s["statistics"]["evaluator_identity"],
            "aggregation": s["statistics"]["aggregation"],
            "aggregation_identity": s["statistics"]["aggregation_identity"],
            "effect_scale": s["statistics"]["effect_scale"],
            "effect_scale_identity": s["statistics"]["effect_scale_identity"],
            "null_direction": s["statistics"]["null_direction"],
            "alternative": s["statistics"]["alternative"],
            "null_threshold": s["statistics"]["null_threshold"],
            "alpha": s["statistics"]["alpha"],
            "practical_threshold": s["statistics"]["practical_threshold"],
            "power": s["statistics"]["power"],
            "planning_standard_deviation": s["statistics"]["planning_standard_deviation"],
            "planning_target_effect": s["statistics"]["planning_target_effect"],
            "planned_n": s["statistics"]["planned_n"],
            "metric_scorer_identity": s["statistics"]["metric_scorer_identity"],
            "task_effect_builder_identity": s["statistics"]["task_effect_builder_identity"],
            "aggregation_implementation_identity": s["statistics"]["aggregation_implementation_identity"],
            "power_planner_identity": s["statistics"]["power_planner_identity"],
        },
        "missingness": {
            "missing_preregistered_task": s["missingness"]["missing_preregistered_task"],
            "complete_case_rescue": s["missingness"]["complete_case_rescue"],
            "n57_rescue": s["missingness"]["n57_rescue"],
            "zero_between_task_variance": s["missingness"]["zero_between_task_variance"],
            "alternate_confirmatory_test": s["missingness"]["alternate_confirmatory_test"],
        },
    }


def scientific_treatment_digest_v6(value: object) -> str:
    return canonical_digest(scientific_treatment_projection_v6(value))


def verify_scientific_bindings(spec: object, artifacts: object, *,
                               repo_root: Path | None = None,
                               lineage_root: Path | None = None) -> None:
    """Cross-check supplied immutable evidence objects, without opening paths.

    The caller must fetch artifacts by a confined path and verify raw bytes.
    This validator then checks canonical identity and cross-artifact semantics.
    """
    is_v6 = type(spec) is dict and spec.get("schema_version") == SCIENTIFIC_SPEC_SCHEMA_V6
    is_v5 = type(spec) is dict and spec.get("schema_version") == SCIENTIFIC_SPEC_SCHEMA_V5
    is_v4 = type(spec) is dict and spec.get("schema_version") == SCIENTIFIC_SPEC_SCHEMA_V4
    is_v3 = type(spec) is dict and spec.get("schema_version") == SCIENTIFIC_SPEC_SCHEMA_V3
    is_v2 = type(spec) is dict and spec.get("schema_version") in {
        SCIENTIFIC_SPEC_SCHEMA_V2, SCIENTIFIC_SPEC_SCHEMA_V3, SCIENTIFIC_SPEC_SCHEMA_V4,
        SCIENTIFIC_SPEC_SCHEMA_V5, SCIENTIFIC_SPEC_SCHEMA_V6}
    s = (parse_scientific_spec_v6(spec) if is_v6
         else parse_scientific_spec_v5(spec) if is_v5
         else parse_scientific_spec_v4(spec) if is_v4
         else parse_scientific_spec_v3(spec) if is_v3
         else parse_scientific_spec_v2(spec) if is_v2
         else parse_scientific_spec(spec))
    required = {"roster", "context", "inventory", "request", "result",
                "qualification", "resource", "feature", "generation"}
    if is_v2:
        required |= {"physical_fit_census", "runtime_manifest"}
    if is_v4 or is_v5 or is_v6:
        required |= {"qualification_lineage"}
    optional = {"generation_verification"} if is_v2 else set()
    if type(artifacts) is not dict or not (required <= set(artifacts) <= (required | optional)):
        raise ValueError("complete evidence graph required")
    refs = {"context": s["routing"]["context_projection"],
            "inventory": s["materialization"]["inventory"],
            "request": s["pre_registration"]["request"],
            "result": s["pre_registration"]["result"],
            "qualification": s["runtime"]["qualification"],
            "resource": s["resource"]["binding"],
            "feature": s["feature_identity"]["attestation"]}
    for name, ref in refs.items():
        obj = artifacts[name]
        if type(obj) is not dict or obj.get("schema_version") != ref["schema_version"] or _payload_digest(obj) != ref["canonical_digest"]:
            raise ValueError(f"{name} reference identity mismatch")
    if is_v2:
        if is_v6:
            from .final_runtime_qualification_v6 import verify_final_runtime_qualification_v6 as verify_qualification
        elif is_v5:
            from .final_runtime_qualification_v5 import verify_final_runtime_qualification_v5 as verify_qualification
        elif is_v4:
            from .final_runtime_qualification_v4 import verify_final_runtime_qualification_v4 as verify_qualification
        elif is_v3:
            from .final_runtime_qualification_v3 import verify_final_runtime_qualification_v3 as verify_qualification
        else:
            from .final_runtime_qualification_v2 import verify_final_runtime_qualification_v2 as verify_qualification
        if is_v4 or is_v5 or is_v6:
            verify_qualification(artifacts["qualification"], artifacts["physical_fit_census"],
                                 artifacts["runtime_manifest"], artifacts["qualification_lineage"],
                                 repo_root=repo_root, lineage_root=lineage_root)
        else:
            verify_qualification(artifacts["qualification"], artifacts["physical_fit_census"],
                                 artifacts["runtime_manifest"], repo_root=repo_root)
        if s["artifact_classification"] == "FROZEN_SCIENTIFIC_SPEC" and artifacts["qualification"]["artifact_classification"] != "FINAL_RUNTIME_QUALIFICATION":
            raise ValueError("frozen scientific spec requires final runtime qualification")
    roster = artifacts["roster"]
    if (type(roster) is not dict or _payload_digest(roster) != s["population"]["roster_digest"]
            or roster.get("schema_version") != ROSTER_SCHEMA
            or roster.get("roster_id") != s["population"]["roster_id"]
            or roster.get("ordered_task_ids") != s["population"]["ordered_task_ids"]):
        raise ValueError("frozen roster identity/order mismatch")
    roster_rows = roster.get("entries")
    if type(roster_rows) is not list or len(roster_rows) != len(s["custody"]["entries"]):
        raise ValueError("roster custody entries missing")
    for row, bound in zip(roster_rows, s["custody"]["entries"], strict=True):
        for key, roster_key in (("task_id", "openml_task_id"), ("snapshot_manifest_digest", "snapshot_manifest_digest"),
                                ("task_manifest_digest", "task_manifest_digest"),
                                ("role_assignment_digest", "dataset_role_assignment_digest"),
                                ("split_manifest_digest", "development_nested_split_manifest_digest"),
                                ("source_arff_sha256", "physical_dataset_content_digest")):
            if bound[key] != row.get(roster_key):
                raise ValueError(f"roster custody {key} mismatch")
    context, inventory, request, result = (artifacts[k] for k in ("context", "inventory", "request", "result"))
    qual, resource, feature, generation = (artifacts[k] for k in ("qualification", "resource", "feature", "generation"))
    p, routing, model, runtime = (s[k] for k in ("population", "routing", "model", "runtime"))
    for obj in (context, inventory, request):
        if obj.get("roster_digest") != p["roster_digest"] or obj.get("roster_id") != p["roster_id"]:
            raise ValueError("evidence roster mismatch")
    if inventory.get("roster_order") != p["ordered_task_ids"] or request.get("roster_order") != p["ordered_task_ids"]:
        raise ValueError("evidence roster ordering mismatch")
    if context.get("task_count") != len(p["ordered_task_ids"]) or context.get("token_budget") != s["search"]["context_budget_tokens"]:
        raise ValueError("context count/budget mismatch")
    context_rows = context.get("tasks")
    if type(context_rows) is not list or [row.get("task_id") for row in context_rows] != p["ordered_task_ids"]:
        raise ValueError("context task order mismatch")
    for row in context_rows:
        allowed = routing["model_admissible_task_ids"] if row.get("routing") == "MODEL_ADMISSIBLE" else routing["context_fallback_task_ids"]
        if row.get("routing") not in {"MODEL_ADMISSIBLE", "FALLBACK_MODEL_CONTEXT_BUDGET"} or row["task_id"] not in allowed:
            raise ValueError("routing task mismatch")
    if canonical_digest([{"task_id": row["task_id"], "routing": row["routing"]} for row in context_rows]) != routing["routing_identity"]:
        raise ValueError("routing identity mismatch")
    if canonical_digest([{"task_id": row["task_id"], "prompt_payload_sha256": row["prompt_payload_sha256"]} for row in context_rows]) != routing["prompt_payload_graph_identity"]:
        raise ValueError("prompt payload graph mismatch")
    if inventory.get("context_projection_digest") != routing["context_projection"]["canonical_digest"]:
        raise ValueError("inventory context mismatch")
    if (inventory.get("artifact_classification") != s["materialization"]["classification"]
            or inventory.get("roster_task_count") != len(p["ordered_task_ids"])
            or inventory.get("feature_identity_schema") != s["feature_identity"]["schema_version"]
            or inventory.get("materializer", {}).get("identity") != s["materialization"]["materializer_identity"]):
        raise ValueError("inventory classification/component mismatch")
    if inventory.get("runtime_source_identity") != runtime["source_identity"] or request.get("runtime_source_identity") != runtime["source_identity"]:
        raise ValueError("inventory/request runtime mismatch")
    if [row.get("task_id") for row in inventory.get("tasks", [])] != p["ordered_task_ids"]:
        raise ValueError("inventory task order mismatch")
    parity_rows = [{"task_id": row["task_id"], "digest": row.get("parity_attestation_digest")}
                   for row in inventory["tasks"]]
    if canonical_digest(parity_rows) != s["materialization"]["parity_attestation_inventory_digest"]:
        raise ValueError("inventory parity graph mismatch")
    for row, bound in zip(inventory["tasks"], s["custody"]["entries"], strict=True):
        for key, inventory_key in (("snapshot_manifest_digest", "source_snapshot_digest"),
                                   ("task_manifest_digest", "task_manifest_digest"),
                                   ("split_manifest_digest", "split_manifest_digest"),
                                   ("source_arff_sha256", "source_arff_sha256")):
            if bound[key] != row.get(inventory_key):
                raise ValueError(f"inventory custody {key} mismatch")
    if request.get("runtime_source_file_count") != runtime["source_file_count"]:
        raise ValueError("request runtime file count mismatch")
    if request.get("materialization_inventory", {}).get("canonical_digest") != s["materialization"]["inventory"]["canonical_digest"]:
        raise ValueError("request inventory mismatch")
    if request.get("context_projection", {}).get("canonical_digest") != routing["context_projection"]["canonical_digest"]:
        raise ValueError("request context mismatch")
    if request.get("parity_attestation_inventory_digest") != s["materialization"]["parity_attestation_inventory_digest"]:
        raise ValueError("request parity mismatch")
    if result.get("parity_attestation_inventory_digest") != s["materialization"]["parity_attestation_inventory_digest"]:
        raise ValueError("result parity mismatch")
    if result.get("qualification_request_digest") != s["pre_registration"]["request"]["canonical_digest"] or result.get("result") != s["pre_registration"]["result_status"]:
        raise ValueError("pre-registration request/result mismatch")
    for name, expected in (("runtime_source_identity", runtime["source_identity"]),
                           ("runtime_source_file_count", runtime["source_file_count"]),
                           ("inventory_v2_digest", s["materialization"]["inventory"]["canonical_digest"]),
                           ("context_projection_digest", routing["context_projection"]["canonical_digest"]),
                           ("model_generation_semantics_identity", model["generation_semantics_identity"]),
                           ("ollama_runtime_bundle_identity", model["runtime_bundle_identity"]),
                           ("model_metadata_identity", model["metadata_identity"]),
                           ("external_attestor_identity", model["external_attestor_identity"]),
                           ("model_runtime_readiness_policy_identity", model["readiness_policy_identity"]),
                           ("resource_policy_identity", s["resource"]["binding"]["canonical_digest"]),
                           ("successor_execution_spec_schema", s["contracts"]["execution_spec_schema"]),
                           ("workload_authorization_schema", s["contracts"]["authorization_schema"])):
        if result.get(name) != expected:
            raise ValueError(f"pre-registration result {name} mismatch")
    if qual.get("runtime_source_identity") != runtime["source_identity"] or qual.get("runtime_source_file_count") != runtime["source_file_count"]:
        raise ValueError("qualification runtime mismatch")
    if (qual.get("classification") != "FINAL_RUNTIME_QUALIFIED_PRE_S24C"
            or qual.get("ready_for_final_s24c_freeze") is not True
            or qual.get("s24c_frozen") is not False
            or qual.get("real_final_scientific_specification_created" if is_v2 else "real_experiment_specification_created") is not False
            or qual.get("real_workload_authorization_created") is not False
            or qual.get("scientific_execution_commitment_created") is not False
            or qual.get("final_treatment_digest_created") is not False):
        raise ValueError("runtime qualification is not a clean pre-freeze qualification")
    for name, expected in (("model_generation_semantics_identity", model["generation_semantics_identity"]),
                           ("model_metadata_identity", model["metadata_identity"]),
                           ("ollama_runtime_bundle_identity", model["runtime_bundle_identity"]),
                           ("external_attestor_identity", model["external_attestor_identity"]),
                           ("model_runtime_readiness_policy_identity", model["readiness_policy_identity"]),
                           ("resource_policy_identity", s["resource"]["binding"]["canonical_digest"]),
                           ("successor_execution_spec_schema", s["contracts"]["execution_spec_schema"]),
                           ("workload_authorization_schema", s["contracts"]["authorization_schema"])):
        if qual.get(name) != expected:
            raise ValueError(f"qualification {name} mismatch")
    if qual.get("evidence", {}).get("pre_registration_request_v2", {}).get("canonical_digest") != s["pre_registration"]["request"]["canonical_digest"] or qual.get("evidence", {}).get("pre_registration_result_v2", {}).get("canonical_digest") != s["pre_registration"]["result"]["canonical_digest"]:
        raise ValueError("qualification pre-registration evidence mismatch")
    if (qual.get("parity_attestation_inventory_digest") != s["materialization"]["parity_attestation_inventory_digest"]
            or qual.get("parity_checker_identity") != s["materialization"]["parity_checker_identity"]):
        raise ValueError("qualification parity/checker mismatch")
    for label, expected in (("context_projection", routing["context_projection"]),
                            ("inventory_v2", s["materialization"]["inventory"]),
                            ("feature_identity", s["feature_identity"]["attestation"])):
        linked = qual.get("evidence", {}).get(label, {})
        if linked.get("canonical_digest") != expected["canonical_digest"] or linked.get("raw_sha256") != expected["raw_sha256"]:
            raise ValueError(f"qualification {label} binding mismatch")
    if is_v2:
        for name, expected in (("roster_id", s["population"]["roster_id"]),
                               ("roster_digest", s["population"]["roster_digest"]),
                               ("roster_task_count", s["population"]["planned_task_count"]),
                               ("pre_registration_request_schema", REQUEST_SCHEMA),
                               ("pre_registration_result_schema", RESULT_SCHEMA)):
            _equals(qual[name], expected, f"qualification {name}")
        linked_res = qual["evidence"]["resource_policy_binding"]
        if linked_res["canonical_digest"] != s["resource"]["binding"]["canonical_digest"] or linked_res["raw_sha256"] != s["resource"]["binding"]["raw_sha256"]:
            raise ValueError("qualification resource_policy_binding binding mismatch")
        qual_gen_ref = qual["evidence"]["generation_semantics"]
        if not re.fullmatch(r"vixana\.v6\.q1_r[0-9]+(?:_r[0-9]+)?-generation-semantics-verification/1\.0",
                            qual_gen_ref.get("schema_version", "")):
            raise ValueError("qualification generation semantics verification schema")
        _ref(qual_gen_ref, qual_gen_ref["schema_version"], "qualification generation_semantics")
        gen_ver = artifacts.get("generation_verification")
        if gen_ver is None and repo_root is not None:
            gen_ver = read_scientific_reference(repo_root, qual_gen_ref)
        if gen_ver is not None:
            if not re.fullmatch(r"vixana\.v6\.q1_r[0-9]+(?:_r[0-9]+)?-generation-semantics-verification/1\.0",
                                gen_ver.get("schema_version", "")):
                raise ValueError("generation verification schema")
            if gen_ver.get("schema_version") != qual_gen_ref["schema_version"]:
                raise ValueError("generation verification schema mismatch")
            if canonical_digest(gen_ver) != qual_gen_ref["canonical_digest"]:
                raise ValueError("generation verification digest mismatch")
            if "model_generation_semantics_identity" not in gen_ver:
                raise ValueError("generation verification missing underlying semantic identity")
            if gen_ver.get("model_generation_semantics_identity") != model["generation_semantics_identity"]:
                raise ValueError("generation verification model identity mismatch")
            if gen_ver.get("source_candidate_raw_sha256") and gen_ver["source_candidate_raw_sha256"] != s["model"]["generation_semantics_artifact"]["raw_sha256"]:
                raise ValueError("generation verification source candidate raw_sha256 mismatch")
        elif repo_root is not None or s.get("artifact_classification") == "FROZEN_SCIENTIFIC_SPEC":
            raise ValueError("generation verification artifact required")
    if (feature.get("runtime_source_identity") != runtime["source_identity"]
            or feature.get("tasks_checked") != s["feature_identity"]["tasks_checked"]
            or feature.get("features_checked") != s["feature_identity"]["features_checked"]):
        raise ValueError("feature attestation mismatch")
    counts = feature.get("counts", {})
    for key, artifact_key in (("source", "source_name_collisions"), ("display", "prompt_display_collisions"),
                              ("execution", "execution_id_collisions"), ("storage", "storage_name_collisions"),
                              ("ambiguous_reference", "ambiguous_reference_resolutions")):
        if counts.get(artifact_key) != s["feature_identity"]["collision_counts"][key]:
            raise ValueError("feature collision accounting mismatch")
    if resource.get("canonical_digest") != s["resource"]["binding"]["canonical_digest"] or resource.get("worker_policy_digest") != s["resource"]["worker_policy_digest"]:
        raise ValueError("resource policy identity mismatch")
    policy = resource.get("worker_policy", {})
    if canonical_digest(policy) != resource["worker_policy_digest"]:
        raise ValueError("worker policy digest mismatch")
    for field, policy_field in (("input_materialization_ceiling_bytes", "max_input_materialization_bytes"),
                                ("control_bundle_ceiling_bytes", "max_control_bundle_bytes"),
                                ("worker_residual_ceiling_bytes", "max_cache_bytes"),
                                ("model_artifact_ceiling_bytes", "max_artifact_bytes"),
                                ("worker_memory_ceiling_bytes", "memory_threshold_bytes"),
                                ("worker_watchdog_seconds", "per_attempt_wall_seconds")):
        if s["resource"][field] != policy.get(policy_field):
            raise ValueError(f"resource {field} mismatch")
    if s["resource"]["model_request_timeout_seconds"] != resource.get("model_request_timeout_seconds"):
        raise ValueError("model timeout mismatch")
    if generation.get("schema_version") != GENERATION_SCHEMA or _payload_digest(generation) != model["generation_semantics_identity"]:
        raise ValueError("generation semantics identity mismatch")
    for key, artifact_key in (("name", "model_name"), ("digest", "model_digest"),
                              ("metadata_identity", "model_metadata_digest"),
                              ("runtime_bundle_identity", "runtime_bundle_digest"),
                              ("server_version", "server_version")):
        if generation.get(artifact_key) != model[key]:
            raise ValueError(f"generation {artifact_key} mismatch")
    if generation.get("explicit_options") != {k: model["generation_options"][k] for k in ("seed", "num_ctx", "num_predict", "temperature", "top_p", "top_k")}:
        raise ValueError("generation options mismatch")
    if generation.get("stream") is not False or generation.get("format_schema_digest") != model["generation_options"]["format_schema_digest"]:
        raise ValueError("generation structured format mismatch")
    if generation.get("expected_environment") != {"OLLAMA_*": {}}:
        raise ValueError("generation environment mismatch")


def verify_scientific_bindings_from_root(spec: object, repo_root: Path) -> None:
    """Read every bound evidence artifact by confined path, raw SHA and schema.

    This is the pre-freeze entry point. Supplying unchecked in-memory evidence
    directly to ``verify_scientific_bindings`` is for synthetic contract tests.
    """
    is_v6 = type(spec) is dict and spec.get("schema_version") == SCIENTIFIC_SPEC_SCHEMA_V6
    is_v5 = type(spec) is dict and spec.get("schema_version") == SCIENTIFIC_SPEC_SCHEMA_V5
    is_v4 = type(spec) is dict and spec.get("schema_version") == SCIENTIFIC_SPEC_SCHEMA_V4
    is_v3 = type(spec) is dict and spec.get("schema_version") == SCIENTIFIC_SPEC_SCHEMA_V3
    is_v2 = type(spec) is dict and spec.get("schema_version") in {
        SCIENTIFIC_SPEC_SCHEMA_V2, SCIENTIFIC_SPEC_SCHEMA_V3, SCIENTIFIC_SPEC_SCHEMA_V4,
        SCIENTIFIC_SPEC_SCHEMA_V5, SCIENTIFIC_SPEC_SCHEMA_V6}
    s = (parse_scientific_spec_v6(spec) if is_v6
         else parse_scientific_spec_v5(spec) if is_v5
         else parse_scientific_spec_v4(spec) if is_v4
         else parse_scientific_spec_v3(spec) if is_v3
         else parse_scientific_spec_v2(spec) if is_v2
         else parse_scientific_spec(spec))
    refs = {
        "roster": s["population"]["roster_artifact"],
        "context": s["routing"]["context_projection"],
        "inventory": s["materialization"]["inventory"],
        "request": s["pre_registration"]["request"],
        "result": s["pre_registration"]["result"],
        "qualification": s["runtime"]["qualification"],
        "resource": s["resource"]["binding"],
        "feature": s["feature_identity"]["attestation"],
        "generation": s["model"]["generation_semantics_artifact"],
    }
    graph = {name: read_scientific_reference(repo_root, ref) for name, ref in refs.items()}
    if is_v2:
        if is_v6:
            from .final_runtime_qualification_v6 import verify_final_runtime_qualification_v6 as verify_qualification
        elif is_v5:
            from .final_runtime_qualification_v5 import verify_final_runtime_qualification_v5 as verify_qualification
        elif is_v4:
            from .final_runtime_qualification_v4 import verify_final_runtime_qualification_v4 as verify_qualification
        elif is_v3:
            from .final_runtime_qualification_v3 import verify_final_runtime_qualification_v3 as verify_qualification
        else:
            from .final_runtime_qualification_v2 import verify_final_runtime_qualification_v2 as verify_qualification
        qualification = graph["qualification"]
        graph["physical_fit_census"] = read_scientific_reference(
            repo_root, qualification["physical_fit_provenance"]["census"])
        graph["runtime_manifest"] = read_scientific_reference(
            repo_root, qualification["evidence"]["runtime_identity_manifest"])
        if "generation_semantics" in qualification.get("evidence", {}):
            graph["generation_verification"] = read_scientific_reference(
                repo_root, qualification["evidence"]["generation_semantics"])
        if is_v6 or is_v5 or is_v4:
            graph["qualification_lineage"] = read_scientific_reference(repo_root, qualification["qualification_lineage"])
            verify_qualification(qualification, graph["physical_fit_census"],
                                 graph["runtime_manifest"], graph["qualification_lineage"], repo_root=repo_root)
        else:
            verify_qualification(qualification, graph["physical_fit_census"],
                                 graph["runtime_manifest"], repo_root=repo_root)
    verify_scientific_bindings(s, graph, repo_root=repo_root if is_v2 else None)


def parse_freeze_record(value: object) -> dict[str, Any]:
    return _parse_freeze_record_version(value, FREEZE_RECORD_SCHEMA, SCIENTIFIC_SPEC_SCHEMA, QUALIFICATION_SCHEMA)


def parse_freeze_record_v2(value: object) -> dict[str, Any]:
    return _parse_freeze_record_version(value, FREEZE_RECORD_SCHEMA_V2,
                                        SCIENTIFIC_SPEC_SCHEMA_V2, QUALIFICATION_SCHEMA_V2)


def parse_freeze_record_v3(value: object) -> dict[str, Any]:
    return _parse_freeze_record_version(value, FREEZE_RECORD_SCHEMA_V3,
                                        SCIENTIFIC_SPEC_SCHEMA_V3, QUALIFICATION_SCHEMA_V3)


def parse_freeze_record_v4(value: object) -> dict[str, Any]:
    return _parse_freeze_record_version(value, FREEZE_RECORD_SCHEMA_V4,
                                        SCIENTIFIC_SPEC_SCHEMA_V4, QUALIFICATION_SCHEMA_V4)


def parse_freeze_record_v5(value: object) -> dict[str, Any]:
    return _parse_freeze_record_version(value, FREEZE_RECORD_SCHEMA_V5,
                                        SCIENTIFIC_SPEC_SCHEMA_V5, QUALIFICATION_SCHEMA_V5)


def parse_freeze_record_v5_json(raw: bytes | str) -> dict[str, Any]:
    return parse_freeze_record_v5(json.loads(raw, object_pairs_hook=_json_pairs, parse_constant=_reject_constant))


def parse_freeze_record_v6(value: object) -> dict[str, Any]:
    return _parse_freeze_record_version(value, FREEZE_RECORD_SCHEMA_V6,
                                        SCIENTIFIC_SPEC_SCHEMA_V6, QUALIFICATION_SCHEMA_V6)


def parse_freeze_record_v6_json(raw: bytes | str) -> dict[str, Any]:
    return parse_freeze_record_v6(json.loads(raw, object_pairs_hook=_json_pairs, parse_constant=_reject_constant))


def parse_freeze_record_v4_json(raw: bytes | str) -> dict[str, Any]:
    return parse_freeze_record_v4(json.loads(raw, object_pairs_hook=_json_pairs, parse_constant=_reject_constant))


def parse_freeze_record_v3_json(raw: bytes | str) -> dict[str, Any]:
    return parse_freeze_record_v3(json.loads(raw, object_pairs_hook=_json_pairs, parse_constant=_reject_constant))


def parse_freeze_record_v2_json(raw: bytes | str) -> dict[str, Any]:
    return parse_freeze_record_v2(json.loads(raw, object_pairs_hook=_json_pairs, parse_constant=_reject_constant))


def _parse_freeze_record_version(value: object, schema: str, spec_schema: str,
                                 qualification_schema: str) -> dict[str, Any]:
    _exact_tree(value, FREEZE_FIELDS, "freeze record")
    r = value
    _equals(r["schema_version"], schema, "freeze schema")
    if r["artifact_classification"] not in {"DEVELOPMENT_TEST", "FINAL_S24C_FREEZE"}:
        raise ValueError("freeze classification")
    _identity(r["experiment_id"], "freeze experiment ID")
    _ref(r["scientific_specification"], spec_schema, "frozen scientific specification")
    _ref(r["runtime_qualification"], qualification_schema, "freeze qualification")
    _ref(r["pre_registration_request"], REQUEST_SCHEMA, "freeze pre-registration request")
    _ref(r["pre_registration_result"], RESULT_SCHEMA, "freeze pre-registration result")
    for key in ("treatment_digest", "runtime_source_identity"):
        _digest(r[key], key)
    try:
        timestamp = datetime.fromisoformat(r["freeze_timestamp_utc"].replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("invalid freeze timestamp") from exc
    if timestamp.tzinfo is None or not r["historical_transition_chain"]:
        raise ValueError("freeze timestamp/transition chain missing")
    if len(r["historical_transition_chain"]) < 5:
        raise ValueError("historical transition chain incomplete")
    for link in r["historical_transition_chain"]:
        _identity(link["step_id"], "historical step")
        _digest(link["canonical_digest"], "historical transition")
        _digest(link["raw_sha256"], "historical transition raw")
    if len({link["step_id"] for link in r["historical_transition_chain"]}) != len(r["historical_transition_chain"]):
        raise ValueError("duplicate historical transition step")
    expected_frozen = r["artifact_classification"] == "FINAL_S24C_FREEZE"
    _equals(r["s24c_frozen"], expected_frozen, "freeze state")
    for key in ("real_workload_authorization_created", "scientific_execution_commitment_created",
                "canary_started", "confirmatory_execution_started"):
        _equals(r[key], False, key)
    return r


def parse_freeze_record_json(raw: bytes | str) -> dict[str, Any]:
    return parse_freeze_record(json.loads(raw, object_pairs_hook=_json_pairs, parse_constant=_reject_constant))


def verify_freeze_record_bindings(record: object, specification: object, specification_raw_sha256: str) -> None:
    """Require a future freeze record to identify one exact sealed spec."""
    r = parse_freeze_record(record)
    s = parse_scientific_spec(specification)
    _digest(specification_raw_sha256, "scientific specification raw SHA")
    if r["artifact_classification"] == "FINAL_S24C_FREEZE" and s["artifact_classification"] != "FROZEN_SCIENTIFIC_SPEC":
        raise ValueError("final freeze requires frozen scientific spec")
    checks = (
        (r["experiment_id"], s["experiment"]["experiment_id"]),
        (r["scientific_specification"]["canonical_digest"], scientific_spec_digest(s)),
        (r["scientific_specification"]["raw_sha256"], specification_raw_sha256),
        (r["treatment_digest"], scientific_treatment_digest(s)),
        (r["runtime_source_identity"], s["runtime"]["source_identity"]),
        (r["runtime_qualification"], s["runtime"]["qualification"]),
        (r["pre_registration_request"], s["pre_registration"]["request"]),
        (r["pre_registration_result"], s["pre_registration"]["result"]),
    )
    if any(left != right for left, right in checks):
        raise ValueError("freeze record/specification binding mismatch")


def verify_freeze_record_bindings_v2(record: object, specification: object,
                                     specification_raw_sha256: str,
                                     artifacts: object, *, repo_root: Path | None = None) -> None:
    """Bind a V2 freeze to a fully verified V2 specification/evidence graph."""
    _verify_freeze_record_bindings_modern(record, specification, specification_raw_sha256,
                                          artifacts, repo_root=repo_root, version=2)


def verify_freeze_record_bindings_v3(record: object, specification: object,
                                     specification_raw_sha256: str,
                                     artifacts: object, *, repo_root: Path | None = None) -> None:
    """Bind a V3 freeze to a fully verified V3 specification/evidence graph."""
    _verify_freeze_record_bindings_modern(record, specification, specification_raw_sha256,
                                          artifacts, repo_root=repo_root, version=3)


def verify_freeze_record_bindings_v4(record: object, specification: object,
                                     specification_raw_sha256: str,
                                     artifacts: object, *, repo_root: Path | None = None,
                                     lineage_root: Path | None = None) -> None:
    _verify_freeze_record_bindings_modern(record, specification, specification_raw_sha256,
                                          artifacts, repo_root=repo_root, version=4,
                                          lineage_root=lineage_root)


def verify_freeze_record_bindings_v5(record: object, specification: object,
                                     specification_raw_sha256: str,
                                     artifacts: object, *, repo_root: Path | None = None,
                                     lineage_root: Path | None = None) -> None:
    _verify_freeze_record_bindings_modern(record, specification, specification_raw_sha256,
                                          artifacts, repo_root=repo_root, version=5,
                                          lineage_root=lineage_root)


def verify_freeze_record_direct_bindings_v6(record: object, specification: object,
                                             specification_raw_sha256: str) -> None:
    """Verify cryptographic bindings between a V6 freeze record and a validated V6 spec."""
    r = parse_freeze_record_v6(record)
    s = parse_scientific_spec_v6(specification)
    _digest(specification_raw_sha256, "scientific specification raw SHA")
    if r["artifact_classification"] == "FINAL_S24C_FREEZE" and s["artifact_classification"] != "FROZEN_SCIENTIFIC_SPEC":
        raise ValueError("final freeze requires frozen scientific spec")
    spec_digest = scientific_spec_digest_v6(s)
    treatment_digest = scientific_treatment_digest_v6(s)
    checks = (
        (r["experiment_id"], s["experiment"]["experiment_id"]),
        (r["scientific_specification"]["canonical_digest"], spec_digest),
        (r["scientific_specification"]["raw_sha256"], specification_raw_sha256),
        (r["treatment_digest"], treatment_digest),
        (r["runtime_source_identity"], s["runtime"]["source_identity"]),
        (r["runtime_qualification"], s["runtime"]["qualification"]),
        (r["pre_registration_request"], s["pre_registration"]["request"]),
        (r["pre_registration_result"], s["pre_registration"]["result"]),
    )
    if any(left != right for left, right in checks):
        raise ValueError("freeze V6 record/specification binding mismatch")


def verify_freeze_record_bindings_v6(record: object, specification: object,
                                     specification_raw_sha256: str,
                                     artifacts: object, *, repo_root: Path | None = None,
                                     lineage_root: Path | None = None) -> None:
    _verify_freeze_record_bindings_modern(record, specification, specification_raw_sha256,
                                          artifacts, repo_root=repo_root, version=6,
                                          lineage_root=lineage_root)


def _verify_freeze_record_bindings_modern(record: object, specification: object,
                                           specification_raw_sha256: str,
                                           artifacts: object, *, repo_root: Path | None,
                                           version: int, lineage_root: Path | None = None) -> None:
    r = (parse_freeze_record_v6(record) if version == 6
         else parse_freeze_record_v5(record) if version == 5
         else parse_freeze_record_v4(record) if version == 4
         else parse_freeze_record_v3(record) if version == 3
         else parse_freeze_record_v2(record))
    s = (parse_scientific_spec_v6(specification) if version == 6
         else parse_scientific_spec_v5(specification) if version == 5
         else parse_scientific_spec_v4(specification) if version == 4
         else parse_scientific_spec_v3(specification) if version == 3
         else parse_scientific_spec_v2(specification))
    if r["artifact_classification"] == "FINAL_S24C_FREEZE" and repo_root is None:
        raise ValueError("final freeze requires trusted root verification")
    if repo_root is None:
        verify_scientific_bindings(s, artifacts, lineage_root=lineage_root if version in {4, 5, 6} else None)
    else:
        if read_scientific_reference(repo_root, r["scientific_specification"]) != s:
            raise ValueError("bound scientific specification substituted")
        verify_scientific_bindings_from_root(s, repo_root)
    if version in {4, 5, 6}:
        if repo_root is None:
            lineage = artifacts["qualification_lineage"]
        else:
            qualification = read_scientific_reference(repo_root, s["runtime"]["qualification"])
            lineage = read_scientific_reference(repo_root, qualification["qualification_lineage"])
        expected_chain = [
            {"step_id": event["step_id"],
             "canonical_digest": event["artifact"]["canonical_digest"],
             "raw_sha256": event["artifact"]["raw_sha256"]}
            for event in lineage["events"]
            if event["runtime_before"] != event["runtime_after"]
        ]
        _equals(r["historical_transition_chain"], expected_chain, f"freeze V{version} transition lineage")
    _digest(specification_raw_sha256, "scientific specification raw SHA")
    if r["artifact_classification"] == "FINAL_S24C_FREEZE" and s["artifact_classification"] != "FROZEN_SCIENTIFIC_SPEC":
        raise ValueError("final freeze requires frozen scientific spec")
    spec_digest = (
        scientific_spec_digest_v6(s) if version == 6
        else scientific_spec_digest_v5(s) if version == 5
        else scientific_spec_digest_v4(s) if version == 4
        else scientific_spec_digest_v3(s) if version == 3
        else scientific_spec_digest_v2(s)
    )
    treatment_digest = (
        scientific_treatment_digest_v6(s) if version == 6
        else scientific_treatment_digest_v5(s) if version == 5
        else scientific_treatment_digest_v4(s) if version == 4
        else scientific_treatment_digest_v3(s) if version == 3
        else scientific_treatment_digest_v2(s)
    )
    checks = (
        (r["experiment_id"], s["experiment"]["experiment_id"]),
        (r["scientific_specification"]["canonical_digest"], spec_digest),
        (r["scientific_specification"]["raw_sha256"], specification_raw_sha256),
        (r["treatment_digest"], treatment_digest),
        (r["runtime_source_identity"], s["runtime"]["source_identity"]),
        (r["runtime_qualification"], s["runtime"]["qualification"]),
        (r["pre_registration_request"], s["pre_registration"]["request"]),
        (r["pre_registration_result"], s["pre_registration"]["result"]),
    )
    if any(left != right for left, right in checks):
        raise ValueError("freeze V2 record/specification binding mismatch")
