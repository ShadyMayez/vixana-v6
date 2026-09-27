"""Strict, non-authorizing PRE12 contracts for future runtime qualification."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from .canonical import canonical_digest
from .final_scientific_specification import (
    REF, _digest, _equals, _exact_tree, _identity, _json_pairs, _ref,
    _reject_constant, read_scientific_reference,
)
from .physical_fit_provenance import (
    GATE6_SCHEMA, SCHEMA as TEST_ONLY_SCHEMA, INTENT_SCHEMA,
    census_physical_fits, parse_test_only_fit_record,
)
from .runtime_source_identity import build_runtime_source_manifest
from .sealed_artifact import require_no_symlink_components
from .successor_execution_contract import SUCCESSOR_AUTHORITY_SCHEMA_V2, SUCCESSOR_SPEC_SCHEMA_V3

QUALIFICATION_SCHEMA_V2 = "vixana.v6.final-successor-runtime-qualification/2.0"
CENSUS_SCHEMA_V1 = "vixana.v6.physical-fit-census/1.0"
PROVENANCE_CLASS = {GATE6_SCHEMA: "GATE6_AUTHORIZED_FIT", TEST_ONLY_SCHEMA: "TEST_ONLY_DIRECT_FIT"}
LEDGER_TERMINAL_SCHEMA = "vixana.v6.gate6-fit-terminal-ledger-reference/1.0"
COUNT_KEYS = ("total_real_physical_fits", "gate6_managed_fits", "test_only_direct_fits",
              "completed", "failed", "fault_injected_terminal", "unresolved",
              "duplicates", "unprovenanced", "unknown_artifacts")
FIT_ROW = {"fit_identity": str, "provenance_class": str, "purpose": str,
           "start": REF, "finish": REF, "terminal_outcome": str}
CENSUS_FIELDS = {"schema_version": str, "execution_roots": [str],
                 "fits": [FIT_ROW], "by_purpose": dict,
                 **{key: int for key in COUNT_KEYS}}
EVIDENCE_NAMES = (
    "runtime_identity_manifest", "readiness_observation", "readiness_negative_matrix",
    "generation_semantics", "request_slot_matrix", "send_durability", "split_validation",
    "split_parser_telemetry", "stable_model_source", "feature_identity", "context_projection",
    "context_runtime_binding", "inventory_v2", "final_graph_mutations", "final_integrity",
    "pre_registration_request_v2", "pre_registration_result_v2", "resource_policy_binding",
    "resource_policy_selection_audit", "isolation_readiness", "outer_barrier_crash_authority",
    "initial_isolated_development_execution", "isolated_development_execution",
    "resource_matrix", "reproducibility", "security_review", "full_test_gate", "side_effects",
    "pre8_r2_supersession", "pre9_transition", "q1_r7_failure_report",
    "q1_r9_failure_report", "q1_r10_failure_report", "pre11_transition",
)
QUALIFICATION_FIELDS = {
    "schema_version": str, "artifact_classification": str, "step_id": str,
    "classification": str, "scientific_mode": str,
    "runtime_source_identity": str, "runtime_source_file_count": int,
    "production_source_modifications_during_qualification": int,
    "ready_for_final_s24c_freeze": bool, "s24c_frozen": bool,
    "real_final_scientific_specification_created": bool, "final_treatment_digest_created": bool,
    "real_workload_authorization_created": bool, "scientific_execution_commitment_created": bool,
    "canary_started": bool, "live_model_generation_requests": int,
    "confirmatory_learner_fits": int, "confirmatory_evaluator_invocations": int,
    "new_confirmatory_metric_task_effect_comparison_evidence": int,
    "successor_execution_spec_schema": str, "workload_authorization_schema": str,
    "model_generation_semantics_identity": str, "model_metadata_identity": str,
    "ollama_runtime_bundle_identity": str, "external_attestor_identity": str,
    "model_runtime_readiness_policy_identity": str, "resource_policy_identity": str,
    "roster_id": str, "roster_digest": str, "roster_task_count": int,
    "pre_registration_request_schema": str, "pre_registration_result_schema": str,
    "parity_attestation_inventory_digest": str, "parity_checker_identity": str,
    "fresh_materialization_count": int, "fresh_parity_attestation_count": int,
    "logical_request_slots": int, "physical_send_slots": int, "repair_slots": int,
    "resource_worker_count": int, "final_worker_watchdog_seconds": int,
    "model_request_timeout_seconds": int, "input_materialization_ceiling_bytes": int,
    "generic_json_ceiling_bytes": int, "frozen_split_reader_ceiling_bytes": int,
    "diagnostic_parity_cache_used": bool, "genuine_root_receipt_observation_only": bool,
    "fresh_model_and_isolation_readiness_required_at_scientific_execution": bool,
    "next_step_started": bool, "stop_marker": str,
    "physical_fit_provenance": {
        "test_only_provenance_schema": str, "test_only_intent_schema": str,
        "census": REF, "census_reproduced": bool,
        "by_purpose": dict, **{key: int for key in COUNT_KEYS},
    },
    "evidence": {name: REF for name in EVIDENCE_NAMES},
}


def _safe_relative(path: str) -> None:
    _ref({"schema_version": "vixana.v6.path/1.0", "path": path,
          "canonical_digest": "0" * 64, "raw_sha256": "0" * 64},
         "vixana.v6.path/1.0", "path")


def _parse_purpose(value: object) -> None:
    if type(value) is not dict or not value:
        raise ValueError("purpose count map required")
    for key, count in value.items():
        _purpose_name(key)
        if type(count) is not int or count <= 0:
            raise ValueError("invalid purpose count")


def _purpose_name(value: object) -> None:
    if type(value) is not str or not value or len(value) > 128 or any(ord(c) < 32 for c in value):
        raise ValueError("invalid fit purpose")


def parse_physical_fit_census_v1(value: object) -> dict[str, Any]:
    _exact_tree(value, CENSUS_FIELDS, "physical-fit census")
    c = value
    _equals(c["schema_version"], CENSUS_SCHEMA_V1, "census schema")
    if not c["execution_roots"] or len(set(c["execution_roots"])) != len(c["execution_roots"]):
        raise ValueError("census execution roots missing/duplicated")
    for root in c["execution_roots"]:
        _safe_relative(root)
    _parse_purpose(c["by_purpose"])
    if not c["fits"] or c["fits"] != sorted(c["fits"], key=lambda row: row["fit_identity"]):
        raise ValueError("census fit list missing/unsorted")
    if len({row["fit_identity"] for row in c["fits"]}) != len(c["fits"]):
        raise ValueError("duplicate fit identity")
    derived_purpose: dict[str, int] = {}
    derived = {key: 0 for key in ("gate6_managed_fits", "test_only_direct_fits", "completed", "failed", "fault_injected_terminal")}
    for row in c["fits"]:
        _identity(row["fit_identity"], "fit identity")
        _purpose_name(row["purpose"])
        if row["provenance_class"] not in PROVENANCE_CLASS.values():
            raise ValueError("unknown fit provenance class")
        if row["terminal_outcome"] not in {"COMPLETED", "FAILED", "FAULT_INJECTED_TERMINAL"}:
            raise ValueError("unresolved fit outcome")
        schema = GATE6_SCHEMA if row["provenance_class"] == "GATE6_AUTHORIZED_FIT" else TEST_ONLY_SCHEMA
        _ref(row["start"], schema, "fit start")
        terminal_schema = row["finish"]["schema_version"]
        if terminal_schema != schema and not (schema == GATE6_SCHEMA and
                                              terminal_schema == LEDGER_TERMINAL_SCHEMA and
                                              row["terminal_outcome"] == "FAULT_INJECTED_TERMINAL"):
            raise ValueError("fit terminal provenance class mismatch")
        _ref(row["finish"], terminal_schema, "fit finish")
        derived["gate6_managed_fits" if schema == GATE6_SCHEMA else "test_only_direct_fits"] += 1
        derived[{"COMPLETED": "completed", "FAILED": "failed", "FAULT_INJECTED_TERMINAL": "fault_injected_terminal"}[row["terminal_outcome"]]] += 1
        derived_purpose[row["purpose"]] = derived_purpose.get(row["purpose"], 0) + 1
    if c["total_real_physical_fits"] != len(c["fits"]) or c["by_purpose"] != derived_purpose:
        raise ValueError("census fit/purpose count mismatch")
    for key, count in derived.items():
        _equals(c[key], count, f"census {key}")
    for key in ("unresolved", "duplicates", "unprovenanced", "unknown_artifacts"):
        _equals(c[key], 0, f"census {key}")
    return c


def parse_physical_fit_census_v1_json(raw: bytes | str) -> dict[str, Any]:
    return parse_physical_fit_census_v1(json.loads(raw, object_pairs_hook=_json_pairs, parse_constant=_reject_constant))


def _file_ref(root: Path, path: Path, schema: str) -> dict[str, str]:
    require_no_symlink_components(path)
    relative = path.relative_to(root).as_posix()
    _safe_relative(relative)
    raw = path.read_bytes()
    obj = json.loads(raw, object_pairs_hook=_json_pairs, parse_constant=_reject_constant)
    if obj["schema_version"] != schema:
        raise ValueError("fit provenance schema mismatch")
    return {"schema_version": schema, "path": relative,
            "canonical_digest": _source_record_digest(obj), "raw_sha256": hashlib.sha256(raw).hexdigest()}


def _source_record_digest(value: object) -> str:
    """Canonical identity for PRE11 records whose nanosecond ints exceed RFC 8785 range."""
    def normalized(item: object) -> object:
        if type(item) is int and abs(item) > 9007199254740991:
            return str(item)
        if type(item) is dict:
            return {key: normalized(child) for key, child in item.items()}
        if type(item) is list:
            return [normalized(child) for child in item]
        return item
    return canonical_digest(normalized(value))


def _read_provenance_ref(root: Path, reference: dict[str, str]) -> dict[str, Any]:
    _ref(reference, reference["schema_version"], "physical fit record")
    base = Path(root).resolve(strict=True)
    path = base / reference["path"]
    require_no_symlink_components(path)
    actual = path.resolve(strict=True)
    if not actual.is_relative_to(base) or not actual.is_file():
        raise ValueError("physical fit record escapes root")
    raw = actual.read_bytes()
    if len(raw) > 1024 * 1024 or hashlib.sha256(raw).hexdigest() != reference["raw_sha256"]:
        raise ValueError("physical fit record raw mismatch")
    record = json.loads(raw, object_pairs_hook=_json_pairs, parse_constant=_reject_constant)
    if (record.get("schema_version") != reference["schema_version"] or
            _source_record_digest(record) != reference["canonical_digest"]):
        raise ValueError("physical fit record canonical mismatch")
    return parse_test_only_fit_record(record)


def _ledger_terminal_ref(root: Path, roots: tuple[Path, ...], start: dict[str, Any]) -> dict[str, str]:
    from .physical_fit_provenance import _read_gate6_census_receipt, gate6_proof_path
    from .gate6_authority import Gate6ReceiptKind
    proof_path = gate6_proof_path(Path(start["work_dir_identity"]), start["nonce"])
    require_no_symlink_components(proof_path)
    proof_path.relative_to(root)
    proof = json.loads(proof_path.read_bytes(), object_pairs_hook=_json_pairs, parse_constant=_reject_constant)
    if proof["fit_identity"] != start["fit_identity"]:
        raise ValueError("Gate6 fault proof fit mismatch")
    started_digest = proof["gate6_started_receipt_digest"]
    found = []
    for directory in roots:
        for path in directory.rglob("*fit_attempt_finished.json"):
            require_no_symlink_components(path)
            item = _read_gate6_census_receipt(path, Gate6ReceiptKind.FIT_ATTEMPT_FINISHED)
            if item.get("previous_receipt_digest") == started_digest:
                if item.get("outcome") not in {
                    "FIT_FAILED", "TIMED_OUT", "CANCELLED", "RESOURCE_LIMIT_EXCEEDED", "INTEGRITY_FAILED"
                }:
                    raise ValueError("invalid Gate6 fault terminal")
                found.append(path)
    if len(found) != 1:
        raise ValueError("Gate6 fault terminal missing/duplicated")
    path = found[0]
    raw = path.read_bytes()
    item = json.loads(raw, object_pairs_hook=_json_pairs, parse_constant=_reject_constant)
    return {"schema_version": LEDGER_TERMINAL_SCHEMA, "path": path.relative_to(root).as_posix(),
            "canonical_digest": _source_record_digest(item), "raw_sha256": hashlib.sha256(raw).hexdigest()}


def _read_ledger_terminal(root: Path, reference: dict[str, str]) -> dict[str, Any]:
    from .physical_fit_provenance import _read_gate6_census_receipt
    from .gate6_authority import Gate6ReceiptKind
    _ref(reference, LEDGER_TERMINAL_SCHEMA, "Gate6 terminal ledger")
    base = Path(root).resolve(strict=True)
    path = base / reference["path"]
    require_no_symlink_components(path)
    actual = path.resolve(strict=True)
    if not actual.is_relative_to(base) or not actual.is_file():
        raise ValueError("Gate6 terminal ledger escapes root")
    raw = actual.read_bytes()
    if len(raw) > 1024 * 1024 or hashlib.sha256(raw).hexdigest() != reference["raw_sha256"]:
        raise ValueError("Gate6 terminal ledger raw mismatch")
    item = json.loads(raw, object_pairs_hook=_json_pairs, parse_constant=_reject_constant)
    _read_gate6_census_receipt(actual, Gate6ReceiptKind.FIT_ATTEMPT_FINISHED)
    if _source_record_digest(item) != reference["canonical_digest"]:
        raise ValueError("Gate6 terminal ledger digest mismatch")
    return item


def build_physical_fit_census_v1(repo_root: Path, execution_roots: tuple[str, ...]) -> dict[str, Any]:
    root = Path(repo_root).resolve(strict=True)
    if not execution_roots or len(set(execution_roots)) != len(execution_roots):
        raise ValueError("execution roots missing/duplicated")
    for rel in execution_roots:
        _safe_relative(rel)
    roots = tuple(root / rel for rel in execution_roots)
    for item in roots:
        require_no_symlink_components(item)
        if not item.is_dir():
            raise ValueError("execution root missing")
    summary = census_physical_fits(roots)
    unknown_artifacts = 0
    recognized_artifacts: set[Path] = set()
    for directory in roots:
        for path in directory.rglob("*_fit_finished.json"):
            if path.name not in {"test_only_fit_finished.json", "gate6_physical_fit_finished.json"}:
                continue
            require_no_symlink_components(path)
            finish = parse_test_only_fit_record(json.loads(path.read_bytes(), object_pairs_hook=_json_pairs,
                                                            parse_constant=_reject_constant))
            for label in ("model_artifact", "prediction_artifact"):
                if finish[f"{label}_path"]:
                    recognized_artifacts.add(Path(finish[f"{label}_path"]).resolve(strict=True))
    for directory in roots:
        for path in directory.rglob("*"):
            if path.is_file() and (path.suffix in {".joblib", ".cbm", ".pkl"} or
                                   path.name in {"predictions.json", "pred.json"}):
                require_no_symlink_components(path)
                if path.resolve(strict=True) not in recognized_artifacts:
                    unknown_artifacts += 1
    if any(summary[key] for key in ("unresolved", "duplicates", "unprovenanced")) or unknown_artifacts:
        raise ValueError("physical fit census has defects")
    rows = []
    for directory in roots:
        for path in directory.rglob("*_fit_started.json"):
            if path.name not in {"test_only_fit_started.json", "gate6_physical_fit_started.json"}:
                continue
            if path.is_symlink():
                raise ValueError("symlink fit record")
            start = parse_test_only_fit_record(json.loads(path.read_bytes(), object_pairs_hook=_json_pairs, parse_constant=_reject_constant))
            finish_path = path.with_name(path.name.replace("_started.json", "_finished.json"))
            if finish_path.is_file() and not finish_path.is_symlink():
                finish = parse_test_only_fit_record(json.loads(finish_path.read_bytes(), object_pairs_hook=_json_pairs, parse_constant=_reject_constant))
                if start["fit_identity"] != finish["fit_identity"] or start["provenance_class"] != finish["provenance_class"]:
                    raise ValueError("fit phase mismatch")
                finish_ref = _file_ref(root, finish_path, start["schema_version"])
                outcome = finish["terminal_outcome"]
            elif start["provenance_class"] == "GATE6_AUTHORIZED_FIT":
                finish_ref = _ledger_terminal_ref(root, roots, start)
                outcome = "FAULT_INJECTED_TERMINAL"
            else:
                raise ValueError("terminal physical fit record missing")
            rows.append({"fit_identity": start["fit_identity"], "provenance_class": start["provenance_class"],
                         "purpose": start["purpose"], "start": _file_ref(root, path, start["schema_version"]),
                         "finish": finish_ref, "terminal_outcome": outcome})
    rows.sort(key=lambda row: row["fit_identity"])
    if len(rows) != summary["total_real_physical_fits"]:
        raise ValueError("census row count differs from physical scan")
    return parse_physical_fit_census_v1({"schema_version": CENSUS_SCHEMA_V1,
        "execution_roots": list(execution_roots), "fits": rows, "unknown_artifacts": unknown_artifacts, **summary})


def verify_physical_fit_census_v1(value: object, repo_root: Path) -> None:
    census = parse_physical_fit_census_v1(value)
    for row in census["fits"]:
        for phase in ("start", "finish"):
            if phase == "finish" and row[phase]["schema_version"] == LEDGER_TERMINAL_SCHEMA:
                _read_ledger_terminal(repo_root, row[phase])
                continue
            record = _read_provenance_ref(repo_root, row[phase])
            if (record["fit_identity"] != row["fit_identity"] or
                    record["provenance_class"] != row["provenance_class"] or
                    record["purpose"] != row["purpose"] or
                    record["phase"] != {"start": "STARTED", "finish": "FINISHED"}[phase]):
                raise ValueError("census provenance row mismatch")
    if census != build_physical_fit_census_v1(repo_root, tuple(census["execution_roots"])):
        raise ValueError("census differs from execution roots")


def _parse_final_runtime_qualification_version(value: object, qualification_schema: str,
                                               census_schema: str,
                                               qualification_fields: dict[str, Any] | None = None) -> dict[str, Any]:
    _exact_tree(value, QUALIFICATION_FIELDS if qualification_fields is None else qualification_fields,
                "final runtime qualification")
    q = value
    _equals(q["schema_version"], qualification_schema, "qualification schema")
    if q["artifact_classification"] not in {"DEVELOPMENT_TEST", "FINAL_RUNTIME_QUALIFICATION"}:
        raise ValueError("qualification artifact classification")
    _identity(q["step_id"], "qualification step")
    _equals(q["classification"], "FINAL_RUNTIME_QUALIFIED_PRE_S24C", "qualification classification")
    _equals(q["scientific_mode"], "PERFORMANCE_BLINDED_NONCONFIRMATORY", "scientific mode")
    for key in ("runtime_source_identity", "model_generation_semantics_identity", "model_metadata_identity",
                "ollama_runtime_bundle_identity", "external_attestor_identity", "model_runtime_readiness_policy_identity",
                "resource_policy_identity", "roster_digest", "parity_attestation_inventory_digest", "parity_checker_identity"):
        _digest(q[key], key)
    _identity(q["roster_id"], "roster ID")
    for key in ("ready_for_final_s24c_freeze", "genuine_root_receipt_observation_only",
                "fresh_model_and_isolation_readiness_required_at_scientific_execution"):
        _equals(q[key], True, key)
    for key in ("s24c_frozen", "real_final_scientific_specification_created", "final_treatment_digest_created",
                "real_workload_authorization_created", "scientific_execution_commitment_created", "canary_started",
                "diagnostic_parity_cache_used", "next_step_started"):
        _equals(q[key], False, key)
    _equals(q["stop_marker"], "READY_FOR_HUMAN_REVIEW", "stop marker")
    for key in ("production_source_modifications_during_qualification", "live_model_generation_requests",
                "confirmatory_learner_fits", "confirmatory_evaluator_invocations",
                "new_confirmatory_metric_task_effect_comparison_evidence"):
        _equals(q[key], 0, key)
    for key in ("runtime_source_file_count", "roster_task_count", "fresh_materialization_count",
                "fresh_parity_attestation_count", "resource_worker_count", "final_worker_watchdog_seconds",
                "model_request_timeout_seconds", "input_materialization_ceiling_bytes",
                "generic_json_ceiling_bytes", "frozen_split_reader_ceiling_bytes"):
        if q[key] <= 0:
            raise ValueError(f"invalid {key}")
    if q["logical_request_slots"] < 0 or q["physical_send_slots"] < 0 or q["repair_slots"] < 0:
        raise ValueError("invalid request slots")
    if q["artifact_classification"] == "FINAL_RUNTIME_QUALIFICATION":
        for key, expected in (("roster_task_count", 58), ("fresh_materialization_count", 58),
                              ("fresh_parity_attestation_count", 58), ("logical_request_slots", 222),
                              ("physical_send_slots", 222), ("repair_slots", 0)):
            _equals(q[key], expected, key)
        if q["resource_worker_count"] < 50:
            raise ValueError("final qualification resource worker count")
    _equals(q["successor_execution_spec_schema"], SUCCESSOR_SPEC_SCHEMA_V3, "execution schema")
    _equals(q["workload_authorization_schema"], SUCCESSOR_AUTHORITY_SCHEMA_V2, "authority schema")
    _equals(q["pre_registration_request_schema"], "vixana.v6.pre-registration-qualification-request/2.0", "request schema")
    _equals(q["pre_registration_result_schema"], "vixana.v6.pre-registration-qualification-result/2.0", "result schema")
    p = q["physical_fit_provenance"]
    _equals(p["test_only_provenance_schema"], TEST_ONLY_SCHEMA, "test-only provenance schema")
    _equals(p["test_only_intent_schema"], INTENT_SCHEMA, "test-only intent schema")
    _ref(p["census"], census_schema, "physical-fit census")
    _equals(p["census_reproduced"], True, "census reproduction")
    _parse_purpose(p["by_purpose"])
    for key in COUNT_KEYS:
        if p[key] < 0:
            raise ValueError(f"negative census {key}")
    if p["total_real_physical_fits"] <= 0 or p["gate6_managed_fits"] + p["test_only_direct_fits"] != p["total_real_physical_fits"]:
        raise ValueError("qualification fit count mismatch")
    for key in ("unresolved", "duplicates", "unprovenanced", "unknown_artifacts"):
        _equals(p[key], 0, f"qualification census {key}")
    for name, ref in q["evidence"].items():
        _ref(ref, ref["schema_version"], name)
    return q


def parse_final_runtime_qualification_v2(value: object) -> dict[str, Any]:
    return _parse_final_runtime_qualification_version(value, QUALIFICATION_SCHEMA_V2, CENSUS_SCHEMA_V1)


def parse_final_runtime_qualification_v2_json(raw: bytes | str) -> dict[str, Any]:
    return parse_final_runtime_qualification_v2(json.loads(raw, object_pairs_hook=_json_pairs, parse_constant=_reject_constant))


def verify_final_runtime_qualification_v2(value: object, census: object, runtime_manifest: object,
                                           *, repo_root: Path | None = None) -> None:
    q = parse_final_runtime_qualification_v2(value)
    if q["artifact_classification"] == "FINAL_RUNTIME_QUALIFICATION" and repo_root is None:
        raise ValueError("final qualification requires trusted root verification")
    c = parse_physical_fit_census_v1(census)
    if type(runtime_manifest) is not dict or runtime_manifest.get("schema_version") != "vixana.v6.runtime-source-identity-manifest/2.0":
        raise ValueError("runtime manifest required")
    manifest_payload = {k: v for k, v in runtime_manifest.items() if k != "canonical_digest"}
    identity = canonical_digest(manifest_payload)
    _equals(runtime_manifest.get("canonical_digest"), identity, "runtime manifest digest")
    _equals(q["runtime_source_identity"], identity, "qualified runtime identity")
    _equals(q["runtime_source_file_count"], len(runtime_manifest["files"]), "qualified runtime file count")
    _equals(q["evidence"]["runtime_identity_manifest"]["canonical_digest"], identity, "runtime manifest reference")
    _equals(q["physical_fit_provenance"]["census"]["canonical_digest"], canonical_digest(c), "census digest")
    for key in (*COUNT_KEYS, "by_purpose"):
        _equals(q["physical_fit_provenance"][key], c[key], f"qualification census {key}")
    if repo_root is not None:
        root = Path(repo_root).resolve(strict=True)
        if build_runtime_source_manifest(root) != runtime_manifest:
            raise ValueError("runtime source changed")
        if read_scientific_reference(root, q["physical_fit_provenance"]["census"]) != c:
            raise ValueError("bound census substituted")
        verify_physical_fit_census_v1(c, root)
        first = build_physical_fit_census_v1(root, tuple(c["execution_roots"]))
        second = build_physical_fit_census_v1(root, tuple(c["execution_roots"]))
        if first != c or second != c or canonical_digest(first) != canonical_digest(second):
            raise ValueError("physical fit census reproduction mismatch")
        if read_scientific_reference(root, q["evidence"]["runtime_identity_manifest"]) != runtime_manifest:
            raise ValueError("bound runtime manifest substituted")
        for name, ref in q["evidence"].items():
            read_scientific_reference(root, ref)


def build_final_runtime_qualification_v2(template: dict[str, Any], census: object,
                                         census_reference: dict[str, str], runtime_manifest: dict[str, Any],
                                         runtime_manifest_reference: dict[str, str],
                                         *, repo_root: Path | None = None) -> dict[str, Any]:
    """Derive protected counts and runtime identities; reject a contradictory template."""
    c = parse_physical_fit_census_v1(census)
    q = dict(template)
    p = dict(q["physical_fit_provenance"])
    p.update({key: c[key] for key in (*COUNT_KEYS, "by_purpose")})
    p["census"] = census_reference
    q["physical_fit_provenance"] = p
    q["runtime_source_identity"] = runtime_manifest["canonical_digest"]
    q["runtime_source_file_count"] = len(runtime_manifest["files"])
    q["evidence"] = {**q["evidence"], "runtime_identity_manifest": runtime_manifest_reference}
    verify_final_runtime_qualification_v2(q, c, runtime_manifest, repo_root=repo_root)
    return q
