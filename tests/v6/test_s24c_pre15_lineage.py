"""PRE15 historical lineage and synthetic V4 contract regressions."""

from __future__ import annotations

import copy
import hashlib
import json
import runpy
import shutil
import uuid
from pathlib import Path

import pytest

from backend.automl.v6.canonical import canonical_bytes, canonical_digest
from backend.automl.v6.final_runtime_qualification_lineage import (
    BOOTSTRAP, FAILURE_SCHEMA, LINEAGE_SCHEMA, REMEDIATION_SCHEMA,
    build_bootstrap_events, build_qualification_lineage,
    make_lineage_reference, parse_qualification_lineage_json,
    verify_qualification_lineage,
)
from backend.automl.v6.final_runtime_qualification_v3 import parse_final_runtime_qualification_v3
from backend.automl.v6.final_runtime_qualification_v4 import (
    CURRENT_EVIDENCE_NAMES, QUALIFICATION_SCHEMA_V4,
    build_final_runtime_qualification_v4, parse_final_runtime_qualification_v4,
    verify_final_runtime_qualification_v4,
)
from backend.automl.v6.final_scientific_specification import (
    FREEZE_RECORD_SCHEMA_V3, FREEZE_RECORD_SCHEMA_V4,
    SCIENTIFIC_SPEC_SCHEMA_V3, SCIENTIFIC_SPEC_SCHEMA_V4,
    parse_freeze_record_v3, parse_freeze_record_v4,
    parse_scientific_spec_v3, parse_scientific_spec_v4,
    scientific_treatment_digest_v4, verify_freeze_record_bindings_v4,
    verify_scientific_bindings,
)
from backend.automl.v6.external_execution_root_snapshot import capture_external_execution_root
from backend.automl.v6.physical_fit_census_v2 import (
    build_physical_fit_census_v2, sealed_external_execution_source,
)
from backend.automl.v6.runtime_source_identity import build_runtime_source_manifest

SOURCE_ROOT = Path(__file__).resolve().parents[2]


def _sealed(root: Path, path: str, artifact: dict) -> dict:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(canonical_bytes(artifact) + b"\n")
    return make_lineage_reference(root, path, artifact["schema_version"])


@pytest.fixture(autouse=True)
def isolated_pre15_registry(tmp_path: Path):
    from backend.automl.v6.physical_fit_execution_root_registry import active_registry_context
    import shutil
    ledger = tmp_path / "isolated_pre15_ledger.jsonl"
    with active_registry_context(ledger):
        yield ledger
    shutil.rmtree(tmp_path, ignore_errors=True)


def _register_test_root(path: Path, step_id: str = "pre15") -> None:
    from backend.automl.v6.physical_fit_execution_root_registry import (
        active_registry_ledger_path, register_execution_root, mark_root_active
    )
    ledger = active_registry_ledger_path()
    if ledger:
        rid = register_execution_root(ledger, path, root_kind="EXTERNAL_MANAGED", purpose="PRE15_TEST", step_id=step_id)
        mark_root_active(ledger, rid)


def _event(events: list[dict], kind: str, artifact: dict, ref: dict) -> dict:
    return {
        "sequence": len(events), "event_kind": kind,
        "step_id": artifact["step_id"], "classification": artifact["classification"],
        "artifact": ref, "previous_artifact": events[-1]["artifact"],
        "runtime_before": artifact["runtime_before"], "runtime_after": artifact["runtime_after"],
        "scientific_behavior_changed": False, "statistical_method_changed": False,
        "s24c_frozen": False,
    }


def _future_failure(events: list[dict], step: str) -> dict:
    head = events[-1]["runtime_after"]
    return {
        "schema_version": FAILURE_SCHEMA, "event_kind": "QUALIFICATION_FAILURE",
        "step_id": step,
        "classification": "FINAL_RUNTIME_QUALIFICATION_FAILED_REMEDIATION_REQUIRED",
        "predecessor": events[-1]["artifact"],
        "runtime_before": head, "runtime_after": head,
        "scientific_behavior_changed": False, "statistical_method_changed": False,
        "s24c_frozen": False, "failure_status": "FAIL", "converted_to_pass": False,
    }


def _future_remediation(events: list[dict], step: str, after: dict, reason: str,
                        manifest_ref: dict) -> dict:
    return {
        "schema_version": REMEDIATION_SCHEMA, "event_kind": "CONTRACT_REMEDIATION",
        "step_id": step, "classification": reason, "reason": reason,
        "predecessor": events[-1]["artifact"],
        "runtime_before": events[-1]["runtime_after"], "runtime_after": after,
        "scientific_behavior_changed": False, "statistical_method_changed": False,
        "s24c_frozen": False,
        "previous_failure_classification": "FINAL_RUNTIME_QUALIFICATION_FAILED_REMEDIATION_REQUIRED",
        "previous_failure_invalidated": False, "previous_failure_converted_to_pass": False,
        "previous_remediation_invalidated": False, "new_q1_qualification_required": True,
        "new_runtime_manifest": manifest_ref,
    }


@pytest.fixture
def lineage_root(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    for _, _, path, _ in BOOTSTRAP:
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SOURCE_ROOT / path, target)
    q1r8 = json.loads((root / BOOTSTRAP[0][2]).read_text())
    for ref in q1r8["evidence"].values():
        path = ref["path"]
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            shutil.copyfile(SOURCE_ROOT / path, target)
    return root


def _manifest(lineage_root: Path, count: int, name: str) -> tuple[dict, dict]:
    manifest = {"schema_version": "vixana.v6.runtime-source-identity-manifest/2.0",
                "files": [{"path": f"synthetic/{name}/{i:04d}.py", "raw_sha256": "1" * 64}
                          for i in range(count)]}
    manifest["canonical_digest"] = canonical_digest(manifest)
    ref = _sealed(lineage_root, f"synthetic/{name}_manifest.json", manifest)
    return manifest, ref


def _base_line(lineage_root: Path, manifest: dict, manifest_ref: dict) -> dict:
    events = build_bootstrap_events(lineage_root)
    transition = _future_remediation(
        events, "G6-S24C-PRE15",
        {"identity": manifest["canonical_digest"], "file_count": len(manifest["files"])},
        "FINAL_QUALIFICATION_LINEAGE_CONTRACT_REMEDIATION", manifest_ref)
    ref = _sealed(lineage_root, "synthetic/pre15.json", transition)
    events.append(_event(events, "CONTRACT_REMEDIATION", transition, ref))
    return build_qualification_lineage(events, lineage_root)


def _v4_fixture(lineage_root: Path):
    source = runpy.run_path(str(Path(__file__).with_name("test_s24c_pre12_qualification_v2.py")))
    spec, artifacts = source["fixture"]()
    manifest = artifacts["runtime_manifest"]
    manifest_ref = _sealed(lineage_root, "synthetic/fixture_manifest.json", manifest)
    line = _base_line(lineage_root, manifest, manifest_ref)
    line_ref = _sealed(lineage_root, "synthetic/lineage.json", line)
    old = artifacts["physical_fit_census"]
    census = {key: copy.deepcopy(value) for key, value in old.items() if key != "execution_roots"}
    census["schema_version"] = "vixana.v6.physical-fit-census/2.0"
    census["execution_sources"] = [{
        "kind": "REPOSITORY_EXECUTION_ROOT", "repository_root": "synthetic/execution",
        "snapshot": {}, "source_census_digest": canonical_digest(old)}]
    q = copy.deepcopy(artifacts["qualification"])
    q["schema_version"] = QUALIFICATION_SCHEMA_V4
    q["evidence"] = {name: q["evidence"][name] for name in CURRENT_EVIDENCE_NAMES}
    q["physical_fit_provenance"]["census"]["schema_version"] = census["schema_version"]
    q["physical_fit_provenance"]["census"]["canonical_digest"] = canonical_digest(census)
    q["qualification_lineage"] = line_ref
    artifacts["qualification"] = q
    artifacts["physical_fit_census"] = census
    artifacts["qualification_lineage"] = line
    spec["schema_version"] = SCIENTIFIC_SPEC_SCHEMA_V4
    spec["runtime"]["qualification"]["schema_version"] = QUALIFICATION_SCHEMA_V4
    spec["runtime"]["qualification"]["canonical_digest"] = canonical_digest(q)
    return spec, artifacts, line


def test_bootstrap_and_future_events_verify_without_schema_change(lineage_root: Path) -> None:
    events = build_bootstrap_events(lineage_root)
    assert len(events) == 12
    assert events[-1]["step_id"] == "G6-S24C-Q1-R12"
    manifest, manifest_ref = _manifest(lineage_root, 83, "pre15")
    initial = _base_line(lineage_root, manifest, manifest_ref)
    verify_qualification_lineage(initial, lineage_root)
    future = copy.deepcopy(initial["events"])
    failure = _future_failure(future, "G6-S24C-Q1-R13")
    failure_ref = _sealed(lineage_root, "synthetic/q1_r13.json", failure)
    future.append(_event(future, "QUALIFICATION_FAILURE", failure, failure_ref))
    future_manifest, future_manifest_ref = _manifest(lineage_root, 84, "pre16")
    remediation = _future_remediation(future, "G6-S24C-PRE16",
                                      {"identity": future_manifest["canonical_digest"], "file_count": 84},
                                      "FUTURE_CONTRACT_REMEDIATION", future_manifest_ref)
    remediation_ref = _sealed(lineage_root, "synthetic/pre16.json", remediation)
    future.append(_event(future, "CONTRACT_REMEDIATION", remediation, remediation_ref))
    extended = build_qualification_lineage(future, lineage_root)
    assert extended["head_runtime"]["identity"] == future_manifest["canonical_digest"]
    assert parse_qualification_lineage_json(canonical_bytes(extended)) == extended


def test_future_historical_v4_pass_is_bound_to_its_predecessor(lineage_root: Path) -> None:
    _, artifacts, line = _v4_fixture(lineage_root)
    prior = copy.deepcopy(line)
    prior["artifact_classification"] = "FINAL_QUALIFICATION_LINEAGE"
    prior_ref = _sealed(lineage_root, "synthetic/final_prior_lineage.json", prior)
    q = copy.deepcopy(artifacts["qualification"])
    q["artifact_classification"] = "FINAL_RUNTIME_QUALIFICATION"
    q["step_id"] = "G6-S24C-Q1-R13"
    q["qualification_lineage"] = prior_ref
    q["evidence"] = {
        name: _sealed(lineage_root, f"synthetic/pass_evidence_{name}.json",
                      {"schema_version": "vixana.v6.synthetic-evidence/1.0", "name": name})
        for name in CURRENT_EVIDENCE_NAMES}
    q["evidence"]["runtime_identity_manifest"] = _sealed(
        lineage_root, "synthetic/pass_runtime.json", artifacts["runtime_manifest"])
    q["physical_fit_provenance"]["census"] = _sealed(
        lineage_root, "synthetic/pass_census.json", artifacts["physical_fit_census"])
    q.update(roster_task_count=58, fresh_materialization_count=58,
             fresh_parity_attestation_count=58, logical_request_slots=222,
             physical_send_slots=222, resource_worker_count=50)
    q_ref = _sealed(lineage_root, "synthetic/q1_r13_qualification.json", q)
    events = copy.deepcopy(line["events"])
    runtime = events[-1]["runtime_after"]
    events.append({
        "sequence": len(events), "event_kind": "HISTORICAL_RUNTIME_QUALIFICATION_PASS",
        "step_id": q["step_id"], "classification": q["classification"],
        "artifact": q_ref, "previous_artifact": events[-1]["artifact"],
        "runtime_before": runtime, "runtime_after": runtime,
        "scientific_behavior_changed": False, "statistical_method_changed": False,
        "s24c_frozen": False,
    })
    build_qualification_lineage(events, lineage_root)
    wrong = copy.deepcopy(events)
    wrong[-1]["previous_artifact"] = wrong[-2]["previous_artifact"]
    with pytest.raises(ValueError):
        verify_qualification_lineage({**line, "events": wrong}, lineage_root)


def test_future_scientific_failure_and_remediation_use_stable_shapes(lineage_root: Path) -> None:
    manifest, manifest_ref = _manifest(lineage_root, 83, "scientific_pre15")
    line = _base_line(lineage_root, manifest, manifest_ref)
    events = copy.deepcopy(line["events"])
    stop = _future_failure(events, "G6-S24C-FUTURE-FREEZE")
    stop["event_kind"] = "SCIENTIFIC_FREEZE_FAILURE"
    stop["classification"] = "SCIENTIFIC_SPECIFICATION_SCHEMA_INCOMPLETE"
    stop_ref = _sealed(lineage_root, "synthetic/future_freeze_stop.json", stop)
    events.append(_event(events, stop["event_kind"], stop, stop_ref))
    next_manifest, next_ref = _manifest(lineage_root, 84, "scientific_pre16")
    repair = _future_remediation(events, "G6-S24C-FUTURE-PRE",
                                 {"identity": next_manifest["canonical_digest"], "file_count": 84},
                                 "FUTURE_SCIENTIFIC_CONTRACT_REMEDIATION", next_ref)
    repair["previous_failure_classification"] = stop["classification"]
    repair_ref = _sealed(lineage_root, "synthetic/future_scientific_repair.json", repair)
    events.append(_event(events, "CONTRACT_REMEDIATION", repair, repair_ref))
    build_qualification_lineage(events, lineage_root)


def test_v4_qualification_spec_freeze_and_version_boundaries(lineage_root: Path) -> None:
    spec, artifacts, line = _v4_fixture(lineage_root)
    q = artifacts["qualification"]
    assert set(q["evidence"]) == set(CURRENT_EVIDENCE_NAMES)
    assert "pre14_transition" not in q["evidence"]
    assert "q1_r11_failure_report" not in q["evidence"]
    assert parse_final_runtime_qualification_v4(q) == q
    injected = copy.deepcopy(q)
    injected["evidence"]["q1_r12_failure_report"] = injected["evidence"]["side_effects"]
    with pytest.raises(ValueError):
        parse_final_runtime_qualification_v4(injected)
    verify_final_runtime_qualification_v4(
        q, artifacts["physical_fit_census"], artifacts["runtime_manifest"], line,
        lineage_root=lineage_root)
    with pytest.raises(ValueError):
        parse_final_runtime_qualification_v3(q)
    assert parse_scientific_spec_v4(spec) == spec
    with pytest.raises(ValueError):
        parse_scientific_spec_v3(spec)
    verify_scientific_bindings(spec, artifacts, lineage_root=lineage_root)
    record = {
        "schema_version": FREEZE_RECORD_SCHEMA_V4,
        "artifact_classification": "DEVELOPMENT_TEST",
        "experiment_id": spec["experiment"]["experiment_id"],
        "scientific_specification": {
            "schema_version": SCIENTIFIC_SPEC_SCHEMA_V4, "path": "sealed/spec.json",
            "canonical_digest": canonical_digest(spec), "raw_sha256": "0" * 64},
        "treatment_digest": scientific_treatment_digest_v4(spec),
        "runtime_source_identity": spec["runtime"]["source_identity"],
        "runtime_qualification": spec["runtime"]["qualification"],
        "pre_registration_request": spec["pre_registration"]["request"],
        "pre_registration_result": spec["pre_registration"]["result"],
        "freeze_timestamp_utc": "2026-01-01T00:00:00Z",
        "historical_transition_chain": [
            {"step_id": event["step_id"],
             "canonical_digest": event["artifact"]["canonical_digest"],
             "raw_sha256": event["artifact"]["raw_sha256"]}
            for event in line["events"]
            if event["runtime_before"] != event["runtime_after"]],
        "s24c_frozen": False, "real_workload_authorization_created": False,
        "scientific_execution_commitment_created": False, "canary_started": False,
        "confirmatory_execution_started": False,
    }
    assert parse_freeze_record_v4(record) == record
    with pytest.raises(ValueError):
        parse_freeze_record_v3(record)
    verify_freeze_record_bindings_v4(record, spec, "0" * 64, artifacts,
                                     lineage_root=lineage_root)
    forged_chain = copy.deepcopy(record)
    forged_chain["historical_transition_chain"][-1]["raw_sha256"] = "f" * 64
    with pytest.raises(ValueError):
        verify_freeze_record_bindings_v4(forged_chain, spec, "0" * 64, artifacts,
                                         lineage_root=lineage_root)
    wrong = copy.deepcopy(spec)
    wrong["runtime"]["qualification"]["schema_version"] = "vixana.v6.final-successor-runtime-qualification/3.0"
    with pytest.raises(ValueError):
        parse_scientific_spec_v4(wrong)
    wrong = copy.deepcopy(spec)
    wrong["schema_version"] = SCIENTIFIC_SPEC_SCHEMA_V3
    with pytest.raises(ValueError):
        parse_scientific_spec_v3(wrong)
    wrong = copy.deepcopy(record)
    wrong["scientific_specification"]["schema_version"] = SCIENTIFIC_SPEC_SCHEMA_V3
    with pytest.raises(ValueError):
        parse_freeze_record_v4(wrong)
    wrong = copy.deepcopy(record)
    wrong["schema_version"] = FREEZE_RECORD_SCHEMA_V3
    with pytest.raises(ValueError):
        parse_freeze_record_v3(wrong)


@pytest.mark.parametrize("mutation", [
    "missing_pre14", "missing_q1_r11", "missing_q1_r12", "reorder", "duplicate_sequence",
    "duplicate_artifact", "wrong_kind", "wrong_step", "wrong_classification",
    "wrong_schema", "wrong_raw", "wrong_canonical", "unsafe_path", "latest_path",
    "runtime_before", "runtime_after", "failure_pass", "scientific_change",
    "wrong_head", "truncated_predecessor", "substitute_failure", "substitute_transition",
    "duplicate_under_new_sequence", "duplicate_alias", "unknown_event_shape",
])
def test_negative_lineage_matrix(lineage_root: Path, mutation: str) -> None:
    manifest, manifest_ref = _manifest(lineage_root, 83, "pre15")
    line = _base_line(lineage_root, manifest, manifest_ref)
    bad = copy.deepcopy(line)
    e = bad["events"]
    if mutation == "missing_pre14":
        del e[10]
    elif mutation == "missing_q1_r11":
        del e[9]
    elif mutation == "missing_q1_r12":
        del e[11]
    elif mutation == "reorder":
        e[9], e[10] = e[10], e[9]
    elif mutation == "duplicate_sequence":
        e[11]["sequence"] = e[10]["sequence"]
    elif mutation == "duplicate_artifact":
        e[11]["artifact"] = e[10]["artifact"]
    elif mutation == "wrong_kind":
        e[11]["event_kind"] = "HISTORICAL_RUNTIME_QUALIFICATION_PASS"
    elif mutation == "wrong_step":
        e[11]["step_id"] = "G6-S24C-Q1-R99"
    elif mutation == "wrong_classification":
        e[11]["classification"] = "FINAL_RUNTIME_QUALIFIED_PRE_S24C"
    elif mutation == "wrong_schema":
        e[11]["artifact"]["schema_version"] = "vixana.v6.wrong/1.0"
    elif mutation == "wrong_raw":
        e[11]["artifact"]["raw_sha256"] = "0" * 64
    elif mutation == "wrong_canonical":
        e[11]["artifact"]["canonical_digest"] = "0" * 64
    elif mutation == "unsafe_path":
        e[11]["artifact"]["path"] = "../escape.json"
    elif mutation == "latest_path":
        e[11]["artifact"]["path"] = "backend/outputs/latest.json"
    elif mutation == "runtime_before":
        e[-1]["runtime_before"]["identity"] = "f" * 64
    elif mutation == "runtime_after":
        e[-1]["runtime_after"]["identity"] = "f" * 64
    elif mutation == "failure_pass":
        e[11]["classification"] = "PASS"
    elif mutation == "scientific_change":
        e[-1]["scientific_behavior_changed"] = True
    elif mutation == "wrong_head":
        bad["head_runtime"]["identity"] = "f" * 64
    elif mutation == "truncated_predecessor":
        e[-1]["previous_artifact"] = e[-2]["previous_artifact"]
    elif mutation == "substitute_failure":
        e[11]["artifact"] = e[9]["artifact"]
    elif mutation == "substitute_transition":
        e[10]["artifact"] = e[8]["artifact"]
    elif mutation == "duplicate_under_new_sequence":
        duplicate = copy.deepcopy(e[-1])
        duplicate["sequence"] = len(e)
        duplicate["previous_artifact"] = e[-1]["artifact"]
        e.append(duplicate)
    elif mutation == "duplicate_alias":
        duplicate = copy.deepcopy(e[-1])
        duplicate["sequence"] = len(e)
        duplicate["previous_artifact"] = e[-1]["artifact"]
        duplicate["artifact"]["path"] = "synthetic/pre15_alias.json"
        source = lineage_root / e[-1]["artifact"]["path"]
        alias = lineage_root / duplicate["artifact"]["path"]
        shutil.copyfile(source, alias)
        e.append(duplicate)
    else:
        e[-1]["unexpected"] = 1
    with pytest.raises((ValueError, KeyError)):
        verify_qualification_lineage(bad, lineage_root)


def test_json_and_file_substitution_fail_closed(lineage_root: Path) -> None:
    manifest, manifest_ref = _manifest(lineage_root, 83, "pre15")
    line = _base_line(lineage_root, manifest, manifest_ref)
    with pytest.raises(ValueError):
        parse_qualification_lineage_json(b'{"schema_version":"a","schema_version":"b"}')
    with pytest.raises(ValueError):
        parse_qualification_lineage_json(b'{"x": NaN}')
    path = lineage_root / line["events"][-1]["artifact"]["path"]
    original = path.read_bytes()
    path.write_bytes(original + b" ")
    with pytest.raises(ValueError):
        verify_qualification_lineage(line, lineage_root)
    path.write_bytes(original)
    manifest_path = lineage_root / line["events"][-1]["artifact"]["path"]
    transition = json.loads(manifest_path.read_text())
    runtime_manifest_path = lineage_root / transition["new_runtime_manifest"]["path"]
    saved_manifest = runtime_manifest_path.read_bytes()
    runtime_manifest_path.write_bytes(saved_manifest + b" ")
    with pytest.raises(ValueError):
        verify_qualification_lineage(line, lineage_root)
    runtime_manifest_path.write_bytes(saved_manifest)
    path.unlink()
    path.symlink_to(SOURCE_ROOT / BOOTSTRAP[-1][2])
    with pytest.raises(ValueError):
        verify_qualification_lineage(line, lineage_root)


def test_v4_builder_and_root_verifier_reopen_lineage_and_census(lineage_root: Path) -> None:
    for relative in ("backend/automl/v6/synthetic.py", "backend/main.py",
                     "backend/runtime/architecture_mode.py"):
        path = lineage_root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# synthetic runtime\n")
    source = Path("/tmp") / f"vixana-pre15-test-{uuid.uuid4().hex}"
    source.mkdir(mode=0o700)
    _register_test_root(source, "pre15")
    try:
        mixed = runpy.run_path(str(Path(__file__).with_name("test_s24c_pre11_fit_provenance.py")))
        mixed["test_mixed_census_gate6_completion_and_fault_terminal"](source)
        snapshot_ref = capture_external_execution_root(
            lineage_root, source, capture_mode="DEVELOPMENT_TEST_QUALIFICATION", step_id="pre15")
        shutil.rmtree(source)
        census = build_physical_fit_census_v2(
            lineage_root, [sealed_external_execution_source(lineage_root, snapshot_ref)])
        census_ref = _sealed(lineage_root, "synthetic/census.json", census)
        runtime = build_runtime_source_manifest(lineage_root)
        runtime_ref = _sealed(lineage_root, "synthetic/runtime.json", runtime)
        line = _base_line(lineage_root, runtime, runtime_ref)
        line_ref = _sealed(lineage_root, "synthetic/lineage.json", line)
        fixture = runpy.run_path(str(Path(__file__).with_name("test_s24c_pre12_qualification_v2.py")))
        _, artifacts = fixture["fixture"]()
        q = copy.deepcopy(artifacts["qualification"])
        q["schema_version"] = QUALIFICATION_SCHEMA_V4
        q["evidence"] = {name: _sealed(lineage_root, f"synthetic/evidence_{name}.json",
                         {"schema_version": "vixana.v6.synthetic-evidence/1.0", "name": name})
                         for name in CURRENT_EVIDENCE_NAMES}
        q["qualification_lineage"] = line_ref
        built = build_final_runtime_qualification_v4(
            q, census, census_ref, runtime, runtime_ref, line_ref, repo_root=lineage_root)
        assert built["runtime_source_identity"] == runtime["canonical_digest"]
        assert built["physical_fit_provenance"]["total_real_physical_fits"] == 3
        verify_final_runtime_qualification_v4(built, census, runtime, repo_root=lineage_root)
        forged = copy.deepcopy(line)
        forged["events"][-1]["classification"] = "SPOOFED"
        with pytest.raises(ValueError):
            verify_final_runtime_qualification_v4(built, census, runtime, forged,
                                                  repo_root=lineage_root)
    finally:
        if source.exists():
            shutil.rmtree(source)
        if lineage_root.exists():
            shutil.rmtree(lineage_root)
