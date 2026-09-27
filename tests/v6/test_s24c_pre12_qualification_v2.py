"""Synthetic PRE12 contracts; no real final qualification or scientific freeze."""

from __future__ import annotations

import copy
import hashlib
import json
import runpy
from pathlib import Path

import pytest

from backend.automl.v6.canonical import canonical_bytes, canonical_digest
from backend.automl.v6.final_runtime_qualification_v2 import (
    CENSUS_SCHEMA_V1, COUNT_KEYS, EVIDENCE_NAMES, QUALIFICATION_SCHEMA_V2,
    build_final_runtime_qualification_v2, build_physical_fit_census_v1,
    parse_final_runtime_qualification_v2,
    parse_final_runtime_qualification_v2_json, parse_physical_fit_census_v1,
    verify_final_runtime_qualification_v2, verify_physical_fit_census_v1,
)
from backend.automl.v6.final_scientific_specification import (
    FREEZE_RECORD_SCHEMA_V2, SCIENTIFIC_SPEC_SCHEMA_V2,
    parse_freeze_record, parse_freeze_record_v2, parse_scientific_spec,
    parse_scientific_spec_v2, scientific_treatment_digest_v2,
    verify_freeze_record_bindings_v2, verify_scientific_bindings,
)
from backend.automl.v6.physical_fit_provenance import SCHEMA as TEST_ONLY_SCHEMA
from backend.automl.v6.runtime_source_identity import build_runtime_source_manifest
import shutil


@pytest.fixture(autouse=True)
def cleanup_pre12_scratch(tmp_path: Path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


def _old_fixture():
    return runpy.run_path(str(Path(__file__).with_name("test_s24c_pre10_scientific_contract.py")))["evidence_fixture"]()


def _ref(schema: str, digest: str, name: str = "synthetic") -> dict:
    return {"schema_version": schema, "path": f"sealed/{name}.json",
            "canonical_digest": digest, "raw_sha256": "0" * 64}


def fixture():
    spec, artifacts = _old_fixture()
    manifest = {"schema_version": "vixana.v6.runtime-source-identity-manifest/2.0", "files": [
        {"path": "backend/automl/v6/synthetic.py", "raw_sha256": "1" * 64}]}
    manifest["canonical_digest"] = canonical_digest(manifest)
    artifacts["inventory"]["runtime_source_identity"] = manifest["canonical_digest"]
    inventory_digest = canonical_digest(artifacts["inventory"])
    spec["materialization"]["inventory"]["canonical_digest"] = inventory_digest
    artifacts["feature"]["runtime_source_identity"] = manifest["canonical_digest"]
    spec["feature_identity"]["attestation"]["canonical_digest"] = canonical_digest(artifacts["feature"])
    artifacts["request"]["runtime_source_identity"] = manifest["canonical_digest"]
    artifacts["request"]["runtime_source_file_count"] = 1
    artifacts["request"]["materialization_inventory"]["canonical_digest"] = inventory_digest
    spec["pre_registration"]["request"]["canonical_digest"] = canonical_digest(artifacts["request"])
    artifacts["result"]["runtime_source_identity"] = manifest["canonical_digest"]
    artifacts["result"]["runtime_source_file_count"] = 1
    artifacts["result"]["qualification_request_digest"] = canonical_digest(artifacts["request"])
    artifacts["result"]["inventory_v2_digest"] = inventory_digest
    spec["pre_registration"]["result"]["canonical_digest"] = canonical_digest(artifacts["result"])
    row = {"fit_identity": "fit_1", "provenance_class": "TEST_ONLY_DIRECT_FIT", "purpose": "SYNTHETIC_TEST",
           "start": _ref(TEST_ONLY_SCHEMA, "2" * 64, "start"),
           "finish": _ref(TEST_ONLY_SCHEMA, "3" * 64, "finish"), "terminal_outcome": "COMPLETED"}
    census = {"schema_version": CENSUS_SCHEMA_V1, "execution_roots": ["synthetic/execution"],
              "fits": [row], "by_purpose": {"SYNTHETIC_TEST": 1},
              **{key: (1 if key in {"total_real_physical_fits", "test_only_direct_fits", "completed"} else 0)
                 for key in COUNT_KEYS}}
    parse_physical_fit_census_v1(census)
    old = artifacts["qualification"]
    evidence = {name: _ref("vixana.v6.synthetic-evidence/1.0", "4" * 64, name) for name in EVIDENCE_NAMES}
    for name, section in (("context_projection", "routing"), ("inventory_v2", "materialization"),
                          ("feature_identity", "feature_identity"), ("resource_policy_binding", "resource")):
        key = {"routing": "context_projection", "materialization": "inventory",
               "feature_identity": "attestation", "resource": "binding"}[section]
        evidence[name] = copy.deepcopy(spec[section][key])
    gen_ver = {
        "schema_version": "vixana.v6.q1_r12-generation-semantics-verification/1.0",
        "model_generation_semantics_identity": spec["model"]["generation_semantics_identity"],
        "source_candidate_path": spec["model"]["generation_semantics_artifact"]["path"],
        "source_candidate_raw_sha256": spec["model"]["generation_semantics_artifact"]["raw_sha256"],
    }
    evidence["generation_semantics"] = _ref(
        gen_ver["schema_version"],
        canonical_digest(gen_ver),
        "generation_semantics",
    )
    artifacts["generation_verification"] = gen_ver
    evidence["pre_registration_request_v2"] = copy.deepcopy(spec["pre_registration"]["request"])
    evidence["pre_registration_result_v2"] = copy.deepcopy(spec["pre_registration"]["result"])
    evidence["runtime_identity_manifest"] = _ref(manifest["schema_version"], manifest["canonical_digest"], "runtime")
    q = {
        "schema_version": QUALIFICATION_SCHEMA_V2, "artifact_classification": "DEVELOPMENT_TEST",
        "step_id": "SYNTHETIC_PRE12",
        "classification": "FINAL_RUNTIME_QUALIFIED_PRE_S24C",
        "scientific_mode": "PERFORMANCE_BLINDED_NONCONFIRMATORY",
        "runtime_source_identity": manifest["canonical_digest"], "runtime_source_file_count": 1,
        "production_source_modifications_during_qualification": 0,
        "ready_for_final_s24c_freeze": True, "s24c_frozen": False,
        "real_final_scientific_specification_created": False,
        "final_treatment_digest_created": False, "real_workload_authorization_created": False,
        "scientific_execution_commitment_created": False, "canary_started": False,
        "live_model_generation_requests": 0, "confirmatory_learner_fits": 0,
        "confirmatory_evaluator_invocations": 0,
        "new_confirmatory_metric_task_effect_comparison_evidence": 0,
        "successor_execution_spec_schema": old["successor_execution_spec_schema"],
        "workload_authorization_schema": old["workload_authorization_schema"],
        "model_generation_semantics_identity": old["model_generation_semantics_identity"],
        "model_metadata_identity": old["model_metadata_identity"],
        "ollama_runtime_bundle_identity": old["ollama_runtime_bundle_identity"],
        "external_attestor_identity": old["external_attestor_identity"],
        "model_runtime_readiness_policy_identity": old["model_runtime_readiness_policy_identity"],
        "resource_policy_identity": old["resource_policy_identity"],
        "roster_id": spec["population"]["roster_id"], "roster_digest": spec["population"]["roster_digest"],
        "roster_task_count": 2,
        "pre_registration_request_schema": "vixana.v6.pre-registration-qualification-request/2.0",
        "pre_registration_result_schema": "vixana.v6.pre-registration-qualification-result/2.0",
        "parity_attestation_inventory_digest": old["parity_attestation_inventory_digest"],
        "parity_checker_identity": old["parity_checker_identity"],
        "fresh_materialization_count": 2, "fresh_parity_attestation_count": 2,
        "logical_request_slots": 6, "physical_send_slots": 6, "repair_slots": 0,
        "resource_worker_count": 5, "final_worker_watchdog_seconds": 120,
        "model_request_timeout_seconds": 300, "input_materialization_ceiling_bytes": 734003200,
        "generic_json_ceiling_bytes": 8388608, "frozen_split_reader_ceiling_bytes": 67108864,
        "diagnostic_parity_cache_used": False,
        "genuine_root_receipt_observation_only": True,
        "fresh_model_and_isolation_readiness_required_at_scientific_execution": True,
        "next_step_started": False, "stop_marker": "READY_FOR_HUMAN_REVIEW",
        "physical_fit_provenance": {"test_only_provenance_schema": TEST_ONLY_SCHEMA,
                                    "test_only_intent_schema": "vixana.v6.test-only-physical-fit-intent/1.0",
                                    "census": _ref(CENSUS_SCHEMA_V1, canonical_digest(census), "census"),
                                    "census_reproduced": True, "by_purpose": census["by_purpose"],
                                    **{key: census[key] for key in COUNT_KEYS}},
        "evidence": evidence,
    }
    q = build_final_runtime_qualification_v2(q, census, q["physical_fit_provenance"]["census"],
                                              manifest, evidence["runtime_identity_manifest"])
    artifacts["qualification"] = q
    artifacts["physical_fit_census"] = census
    artifacts["runtime_manifest"] = manifest
    spec["schema_version"] = SCIENTIFIC_SPEC_SCHEMA_V2
    spec["runtime"]["source_identity"] = manifest["canonical_digest"]
    spec["runtime"]["source_file_count"] = 1
    spec["runtime"]["qualification"] = _ref(QUALIFICATION_SCHEMA_V2, canonical_digest(q), "qualification")
    return spec, artifacts


def test_v2_builder_roundtrip_and_scientific_binding():
    spec, artifacts = fixture()
    q = artifacts["qualification"]
    raw = canonical_bytes(q)
    assert parse_final_runtime_qualification_v2_json(raw) == q
    assert canonical_digest(parse_final_runtime_qualification_v2(q)) == canonical_digest(q)
    assert canonical_bytes(parse_final_runtime_qualification_v2(q)) == raw
    verify_final_runtime_qualification_v2(q, artifacts["physical_fit_census"], artifacts["runtime_manifest"])
    assert parse_scientific_spec_v2(spec) == spec
    verify_scientific_bindings(spec, artifacts)
    with pytest.raises(ValueError):
        parse_scientific_spec(spec)


@pytest.mark.parametrize("section,key,bad", [
    ("physical_fit_provenance", "test_only_provenance_schema", "wrong"),
    ("physical_fit_provenance", "census_reproduced", False),
    ("physical_fit_provenance", "total_real_physical_fits", 2),
    ("physical_fit_provenance", "gate6_managed_fits", 1),
    ("physical_fit_provenance", "test_only_direct_fits", 0),
    ("physical_fit_provenance", "completed", 0),
    ("physical_fit_provenance", "failed", 1),
    ("physical_fit_provenance", "fault_injected_terminal", 1),
    ("physical_fit_provenance", "unresolved", 1),
    ("physical_fit_provenance", "duplicates", 1),
    ("physical_fit_provenance", "unprovenanced", 1),
    ("physical_fit_provenance", "unknown_artifacts", 1),
    ("root", "ready_for_final_s24c_freeze", False),
    ("root", "s24c_frozen", True),
    ("root", "real_workload_authorization_created", True),
    ("root", "confirmatory_learner_fits", 1),
    ("root", "runtime_source_file_count", 2),
    ("root", "successor_execution_spec_schema", "wrong"),
    ("root", "workload_authorization_schema", "wrong"),
])
def test_qualification_rejects_protected_mutation(section, key, bad):
    _, artifacts = fixture()
    q = copy.deepcopy(artifacts["qualification"])
    (q if section == "root" else q[section])[key] = bad
    with pytest.raises(ValueError):
        verify_final_runtime_qualification_v2(q, artifacts["physical_fit_census"], artifacts["runtime_manifest"])


@pytest.mark.parametrize("key,bad", [("roster_id", "wrong"), ("resource_policy_identity", "f" * 64)])
def test_qualification_scientific_cross_binding(key, bad):
    spec, artifacts = fixture()
    artifacts["qualification"][key] = bad
    spec["runtime"]["qualification"]["canonical_digest"] = canonical_digest(artifacts["qualification"])
    with pytest.raises(ValueError):
        verify_scientific_bindings(spec, artifacts)


@pytest.mark.parametrize("evidence_name", ["context_projection", "inventory_v2",
                                            "pre_registration_request_v2", "pre_registration_result_v2"])
def test_v2_rejects_evidence_substitution(evidence_name):
    spec, artifacts = fixture()
    artifacts["qualification"]["evidence"][evidence_name]["canonical_digest"] = "f" * 64
    spec["runtime"]["qualification"]["canonical_digest"] = canonical_digest(artifacts["qualification"])
    with pytest.raises(ValueError): verify_scientific_bindings(spec, artifacts)


def test_missing_unknown_and_json_attacks():
    _, artifacts = fixture()
    q = copy.deepcopy(artifacts["qualification"])
    q.pop("physical_fit_provenance")
    with pytest.raises(ValueError): parse_final_runtime_qualification_v2(q)
    q = copy.deepcopy(artifacts["qualification"])
    q["physical_fit_provenance"].pop("census")
    with pytest.raises(ValueError): parse_final_runtime_qualification_v2(q)
    q = copy.deepcopy(artifacts["qualification"])
    q["physical_fit_provenance"]["census"]["extra"] = 1
    with pytest.raises(ValueError): parse_final_runtime_qualification_v2(q)
    q = copy.deepcopy(artifacts["qualification"])
    q["physical_fit_provenance"]["census"]["path"] = "latest/census.json"
    with pytest.raises(ValueError): parse_final_runtime_qualification_v2(q)
    q = copy.deepcopy(artifacts["qualification"])
    q["physical_fit_provenance"]["census"]["path"] = "../census.json"
    with pytest.raises(ValueError): parse_final_runtime_qualification_v2(q)
    raw = json.dumps(artifacts["qualification"])
    with pytest.raises(ValueError): parse_final_runtime_qualification_v2_json(raw.replace('"step_id":', '"step_id": "duplicate", "step_id":', 1))
    with pytest.raises(ValueError): parse_final_runtime_qualification_v2_json(raw.replace('"resource_worker_count": 5', '"resource_worker_count": NaN'))


def test_version_matrix_and_freeze_v2():
    spec, artifacts = fixture()
    old_spec, old_artifacts = _old_fixture()
    verify_scientific_bindings(old_spec, old_artifacts)
    with pytest.raises(ValueError): verify_scientific_bindings(old_spec, artifacts)
    with pytest.raises(ValueError): verify_scientific_bindings(spec, old_artifacts)
    old_record = {"schema_version": "vixana.v6.s24c-scientific-freeze-record/1.0",
                  "artifact_classification": "DEVELOPMENT_TEST", "experiment_id": "synthetic_pre10",
                  "scientific_specification": copy.deepcopy(old_spec["runtime"]["qualification"]),
                  "treatment_digest": "1" * 64, "runtime_source_identity": "1" * 64,
                  "runtime_qualification": old_spec["runtime"]["qualification"],
                  "pre_registration_request": old_spec["pre_registration"]["request"],
                  "pre_registration_result": old_spec["pre_registration"]["result"],
                  "freeze_timestamp_utc": "2026-01-01T00:00:00Z",
                  "historical_transition_chain": [{"step_id": f"SYNTHETIC_{i}",
                      "canonical_digest": "1" * 64, "raw_sha256": "1" * 64} for i in range(5)],
                  "s24c_frozen": False, "real_workload_authorization_created": False,
                  "scientific_execution_commitment_created": False, "canary_started": False,
                  "confirmatory_execution_started": False}
    old_record["scientific_specification"]["schema_version"] = old_spec["schema_version"]
    parse_freeze_record(old_record)
    v2 = copy.deepcopy(old_record)
    v2["schema_version"] = FREEZE_RECORD_SCHEMA_V2
    v2["scientific_specification"] = _ref(SCIENTIFIC_SPEC_SCHEMA_V2, canonical_digest(spec), "spec")
    v2["runtime_qualification"] = spec["runtime"]["qualification"]
    v2["pre_registration_request"] = spec["pre_registration"]["request"]
    v2["pre_registration_result"] = spec["pre_registration"]["result"]
    v2["treatment_digest"] = scientific_treatment_digest_v2(spec)
    v2["runtime_source_identity"] = spec["runtime"]["source_identity"]
    verify_freeze_record_bindings_v2(v2, spec, "0" * 64, artifacts)
    with pytest.raises(ValueError): parse_freeze_record(v2)
    with pytest.raises(ValueError): parse_freeze_record_v2(old_record)
    wrong = copy.deepcopy(v2)
    wrong["runtime_qualification"] = old_spec["runtime"]["qualification"]
    with pytest.raises(ValueError): parse_freeze_record_v2(wrong)


def test_census_builder_reconstructs_managed_fault_and_direct_fit(tmp_path: Path):
    module = runpy.run_path(str(Path(__file__).with_name("test_s24c_pre11_fit_provenance.py")))
    module["test_mixed_census_gate6_completion_and_fault_terminal"](tmp_path)
    census = build_physical_fit_census_v1(tmp_path, ("direct", "managed_completed", "managed_fault", "ledger"))
    assert census["total_real_physical_fits"] == 3
    assert census["gate6_managed_fits"] == 2
    assert census["test_only_direct_fits"] == 1
    assert census["fault_injected_terminal"] == 1
    verify_physical_fit_census_v1(census, tmp_path)
    again = build_physical_fit_census_v1(tmp_path, ("direct", "managed_completed", "managed_fault", "ledger"))
    assert canonical_digest(again) == canonical_digest(census)
    wrong = copy.deepcopy(census)
    wrong["fits"][0]["start"]["raw_sha256"] = "f" * 64
    with pytest.raises(ValueError): verify_physical_fit_census_v1(wrong, tmp_path)
    wrong = copy.deepcopy(census)
    wrong["fits"][0]["start"]["path"] = "../escape.json"
    with pytest.raises(ValueError): parse_physical_fit_census_v1(wrong)
    wrong = copy.deepcopy(census)
    wrong["fits"].append(copy.deepcopy(wrong["fits"][0]))
    with pytest.raises(ValueError): parse_physical_fit_census_v1(wrong)
    wrong = copy.deepcopy(census)
    wrong["fits"][0]["unknown"] = "smuggled"
    with pytest.raises(ValueError): parse_physical_fit_census_v1(wrong)


def test_final_builder_checks_bound_bytes_and_current_runtime(tmp_path: Path):
    for relative in ("backend/automl/v6/synthetic.py", "backend/main.py",
                     "backend/runtime/architecture_mode.py"):
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# synthetic runtime\n")
    execution = tmp_path / "execution"
    execution.mkdir()
    module = runpy.run_path(str(Path(__file__).with_name("test_s24c_pre11_fit_provenance.py")))
    module["test_direct_adapter_fit_has_durable_test_only_start_and_finish"](execution)
    census = build_physical_fit_census_v1(tmp_path, ("execution",))
    manifest = build_runtime_source_manifest(tmp_path)

    def seal(relative: str, payload: dict) -> dict:
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = json.dumps(payload, sort_keys=True, allow_nan=False).encode() + b"\n"
        path.write_bytes(raw)
        digest = canonical_digest({k: v for k, v in payload.items() if k != "canonical_digest"})
        return {"schema_version": payload["schema_version"], "path": relative,
                "canonical_digest": digest, "raw_sha256": hashlib.sha256(raw).hexdigest()}

    census_ref = seal("sealed/census.json", census)
    manifest_ref = seal("sealed/runtime.json", manifest)
    _, graph = fixture()
    q = graph["qualification"]
    q["artifact_classification"] = "FINAL_RUNTIME_QUALIFICATION"
    q.update(roster_task_count=58, fresh_materialization_count=58,
             fresh_parity_attestation_count=58, logical_request_slots=222,
             physical_send_slots=222, resource_worker_count=50)
    q["evidence"] = {name: seal(f"sealed/{name}.json",
                         {"schema_version": "vixana.v6.synthetic-evidence/1.0", "name": name})
                     for name in EVIDENCE_NAMES if name != "runtime_identity_manifest"}
    q["evidence"]["runtime_identity_manifest"] = manifest_ref
    built = build_final_runtime_qualification_v2(q, census, census_ref, manifest, manifest_ref,
                                                  repo_root=tmp_path)
    verify_final_runtime_qualification_v2(built, census, manifest, repo_root=tmp_path)
    wrong = copy.deepcopy(built)
    wrong["physical_fit_provenance"]["census"]["raw_sha256"] = "f" * 64
    with pytest.raises(ValueError): verify_final_runtime_qualification_v2(wrong, census, manifest, repo_root=tmp_path)
    wrong = copy.deepcopy(built)
    wrong["physical_fit_provenance"]["census"]["canonical_digest"] = "f" * 64
    with pytest.raises(ValueError): verify_final_runtime_qualification_v2(wrong, census, manifest, repo_root=tmp_path)
    (tmp_path / "backend/automl/v6/synthetic.py").write_text("# source changed\n")
    with pytest.raises(ValueError): verify_final_runtime_qualification_v2(built, census, manifest, repo_root=tmp_path)
