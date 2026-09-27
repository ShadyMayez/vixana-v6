"""PRE14 detached physical evidence custody."""

from __future__ import annotations

import runpy
import shutil
import json
import copy
import subprocess
import sys
import uuid
import hashlib

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.final_runtime_qualification_v3 import (
    QUALIFICATION_SCHEMA_V3, build_final_runtime_qualification_v3,
    parse_final_runtime_qualification_v3,
    verify_final_runtime_qualification_v3,
)
from backend.automl.v6.final_scientific_specification import (
    SCIENTIFIC_SPEC_SCHEMA_V3, FREEZE_RECORD_SCHEMA_V3,
    parse_scientific_spec_v2, parse_scientific_spec_v3,
    parse_freeze_record_v2, parse_freeze_record_v3,
    scientific_treatment_digest_v3, verify_freeze_record_bindings_v3,
    verify_scientific_bindings,
)
from pathlib import Path

import pytest

from backend.automl.v6.external_execution_root_snapshot import (
    capture_external_execution_root, verify_external_execution_root_snapshot,
)
from backend.automl.v6.physical_fit_census_v2 import (
    build_physical_fit_census_v2, sealed_external_execution_source,
    verify_physical_fit_census_v2,
)
from backend.automl.v6.final_runtime_qualification_v2 import EVIDENCE_NAMES
from backend.automl.v6.runtime_source_identity import build_runtime_source_manifest
from backend.automl.v6.sealed_artifact import write_sealed_artifact


@pytest.fixture(autouse=True)
def isolated_pre14_registry(tmp_path: Path):
    from backend.automl.v6.physical_fit_execution_root_registry import active_registry_context
    import shutil
    ledger = tmp_path / "isolated_pre14_ledger.jsonl"
    with active_registry_context(ledger):
        yield ledger
    shutil.rmtree(tmp_path, ignore_errors=True)


def _register_test_root(path: Path, step_id: str = "pre14") -> None:
    from backend.automl.v6.physical_fit_execution_root_registry import (
        active_registry_ledger_path, register_execution_root, mark_root_active
    )
    ledger = active_registry_ledger_path()
    if ledger:
        rid = register_execution_root(ledger, path, root_kind="EXTERNAL_MANAGED", purpose="PRE14_TEST", step_id=step_id)
        mark_root_active(ledger, rid)


def test_detached_snapshot_survives_original_removal(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    source = Path("/tmp") / f"vixana-pre14-{tmp_path.name}"
    source.mkdir(mode=0o700)
    _register_test_root(source, "q1_r12")
    try:
        previous = runpy.run_path(str(Path(__file__).with_name("test_s24c_pre11_fit_provenance.py")))
        previous["test_mixed_census_gate6_completion_and_fault_terminal"](source)
        ref = capture_external_execution_root(repo, source,
            capture_mode="DEVELOPMENT_TEST_QUALIFICATION", step_id="q1_r12")
        assert "/q1_r12/execution_root_snapshots/" in ref["path"]
        payload = verify_external_execution_root_snapshot(repo, ref)
        assert payload["live_census"]["total_real_physical_fits"] == 3
        census = build_physical_fit_census_v2(repo, [sealed_external_execution_source(repo, ref)])
        shutil.rmtree(source)
        assert verify_external_execution_root_snapshot(repo, ref) == payload
        verify_physical_fit_census_v2(census, repo)
        substituted = copy.deepcopy(census)
        substituted["execution_sources"][0]["snapshot"]["raw_sha256"] = "f" * 64
        with pytest.raises(ValueError):
            verify_physical_fit_census_v2(substituted, repo)
        subprocess.run([sys.executable, "-c",
            "import json,sys; from pathlib import Path; "
            "from backend.automl.v6.external_execution_root_snapshot import verify_external_execution_root_snapshot; "
            "from backend.automl.v6.physical_fit_census_v2 import verify_physical_fit_census_v2; "
            "r=Path(sys.argv[1]); ref=json.loads(sys.argv[2]); c=json.loads(sys.argv[3]); "
            "verify_external_execution_root_snapshot(r,ref); verify_physical_fit_census_v2(c,r)",
            str(repo), json.dumps(ref), json.dumps(census)], check=True)
        tree = repo / payload["tree_relative_path"]
        first = next(path for path in tree.rglob("test_only_fit_started.json"))
        first.write_bytes(first.read_bytes() + b"\n")
        with pytest.raises(ValueError):
            verify_external_execution_root_snapshot(repo, ref)
    finally:
        if source.exists():
            shutil.rmtree(source)
        if repo.exists():
            shutil.rmtree(repo)


def test_external_capture_rejects_arbitrary_root(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        capture_external_execution_root(tmp_path, Path("/etc"),
            capture_mode="DEVELOPMENT_TEST_QUALIFICATION", step_id="pre14")
    with pytest.raises(ValueError):
        capture_external_execution_root(tmp_path, Path("/tmp/vixana-x/../etc"),
            capture_mode="DEVELOPMENT_TEST_QUALIFICATION", step_id="pre14")
    allowed = Path("/tmp") / f"vixana-pre14-link-{uuid.uuid4().hex}"
    allowed.symlink_to(tmp_path, target_is_directory=True)
    try:
        with pytest.raises(ValueError):
            capture_external_execution_root(tmp_path, allowed,
                capture_mode="DEVELOPMENT_TEST_QUALIFICATION", step_id="pre14")
    finally:
        allowed.unlink()


def test_snapshot_mutations_and_reference_substitution_fail(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    source = Path("/tmp") / f"vixana-pre14-negative-{tmp_path.name}"
    source.mkdir(mode=0o700)
    _register_test_root(source, "pre14")
    try:
        previous = runpy.run_path(str(Path(__file__).with_name("test_s24c_pre11_fit_provenance.py")))
        previous["test_mixed_census_gate6_completion_and_fault_terminal"](source)
        ref = capture_external_execution_root(repo, source,
            capture_mode="DEVELOPMENT_TEST_QUALIFICATION", step_id="pre14")
        payload = verify_external_execution_root_snapshot(repo, ref)
        tree = repo / payload["tree_relative_path"]
        for pattern in ("test_only_fit_started.json", "*fit_attempt_finished.json", "*.joblib", "predictions.json"):
            matches = list(tree.rglob(pattern))
            if not matches:
                continue
            path = matches[0]
            original = path.read_bytes()
            path.write_bytes(original + b"x")
            with pytest.raises(ValueError):
                verify_external_execution_root_snapshot(repo, ref)
            path.write_bytes(original)
        extra = tree / "added.joblib"
        extra.write_bytes(b"unknown")
        with pytest.raises(ValueError):
            verify_external_execution_root_snapshot(repo, ref)
        extra.unlink()
        missing = next(tree.rglob("test_only_fit_finished.json"))
        missing_bytes = missing.read_bytes()
        missing.unlink()
        with pytest.raises(ValueError):
            verify_external_execution_root_snapshot(repo, ref)
        missing.write_bytes(missing_bytes)
        link = tree / "escape.joblib"
        link.symlink_to("/etc/passwd")
        with pytest.raises(ValueError):
            verify_external_execution_root_snapshot(repo, ref)
        link.unlink()
        stolen = dict(ref)
        stolen["raw_sha256"] = "0" * 64
        with pytest.raises(ValueError):
            verify_external_execution_root_snapshot(repo, stolen)
        manifest = repo / ref["path"]
        original_manifest = manifest.read_bytes()
        item = json.loads(original_manifest)
        item["source_absolute_root_identity"] = "/tmp/vixana-substituted"
        manifest.write_text(json.dumps(item))
        with pytest.raises(ValueError):
            verify_external_execution_root_snapshot(repo, ref)
        manifest.write_bytes(original_manifest)
        verify_external_execution_root_snapshot(repo, ref)
        for mutation in ("duplicate_path", "wrong_source", "wrong_schema", "scientific_authority",
                         "locked_classification", "manifest_digest"):
            item = json.loads(original_manifest)
            if mutation == "duplicate_path":
                item["files"].append(copy.deepcopy(item["files"][0]))
            elif mutation == "wrong_source":
                item["source_absolute_root_identity"] = "/tmp/vixana-substituted"
            elif mutation == "wrong_schema":
                item["schema_version"] = "vixana.v6.external-execution-root-snapshot/0.0"
            elif mutation == "scientific_authority":
                item["scientific_authority"] = True
            elif mutation == "locked_classification":
                item["capture_classification"] = "LOCKED_EVALUATION"
            else:
                item["file_manifest_digest"] = "f" * 64
            raw = (json.dumps(item, sort_keys=True) + "\n").encode()
            manifest.write_bytes(raw)
            rebound = {**ref, "canonical_digest": canonical_digest(item),
                       "raw_sha256": hashlib.sha256(raw).hexdigest()}
            with pytest.raises(ValueError):
                verify_external_execution_root_snapshot(repo, rebound)
        manifest.write_bytes(original_manifest)
    finally:
        if source.exists():
            shutil.rmtree(source)
        if repo.exists():
            shutil.rmtree(repo)


def test_capture_rejects_live_work_directory_rewrite(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    source = Path("/tmp") / f"vixana-pre14-workdir-{uuid.uuid4().hex}"
    source.mkdir(mode=0o700)
    _register_test_root(source, "pre14")
    try:
        direct = runpy.run_path(str(Path(__file__).with_name("test_s24c_pre11_fit_provenance.py")))
        direct["test_direct_adapter_fit_has_durable_test_only_start_and_finish"](source)
        start = source / "direct" / "test_only_fit_started.json"
        item = json.loads(start.read_text())
        item["work_dir_identity"] = "/tmp/vixana-other-workdir"
        start.write_text(json.dumps(item))
        with pytest.raises(ValueError):
            capture_external_execution_root(repo, source,
                capture_mode="DEVELOPMENT_TEST_QUALIFICATION", step_id="pre14")
    finally:
        if source.exists():
            shutil.rmtree(source)
        if repo.exists():
            shutil.rmtree(repo)


def test_v3_qualification_and_scientific_contracts_are_versioned() -> None:
    fixture = runpy.run_path(str(Path(__file__).with_name("test_s24c_pre12_qualification_v2.py")))["fixture"]
    spec, artifacts = fixture()
    old_census = artifacts["physical_fit_census"]
    census = {key: copy.deepcopy(value) for key, value in old_census.items() if key != "execution_roots"}
    census["schema_version"] = "vixana.v6.physical-fit-census/2.0"
    census["execution_sources"] = [{"kind": "REPOSITORY_EXECUTION_ROOT",
        "repository_root": "synthetic/execution", "snapshot": {},
        "source_census_digest": canonical_digest(old_census)}]
    q = copy.deepcopy(artifacts["qualification"])
    q["schema_version"] = QUALIFICATION_SCHEMA_V3
    q["physical_fit_provenance"]["census"]["schema_version"] = census["schema_version"]
    q["physical_fit_provenance"]["census"]["canonical_digest"] = canonical_digest(census)
    assert parse_final_runtime_qualification_v3(q) == q
    from backend.automl.v6.final_runtime_qualification_v2 import parse_final_runtime_qualification_v2
    with pytest.raises(ValueError):
        parse_final_runtime_qualification_v2(q)
    verify_final_runtime_qualification_v3(q, census, artifacts["runtime_manifest"])
    spec["schema_version"] = SCIENTIFIC_SPEC_SCHEMA_V3
    spec["runtime"]["qualification"]["schema_version"] = QUALIFICATION_SCHEMA_V3
    spec["runtime"]["qualification"]["canonical_digest"] = canonical_digest(q)
    artifacts["qualification"] = q
    artifacts["physical_fit_census"] = census
    assert parse_scientific_spec_v3(spec) == spec
    with pytest.raises(ValueError):
        parse_scientific_spec_v2(spec)
    verify_scientific_bindings(spec, artifacts)
    freeze = {"schema_version": FREEZE_RECORD_SCHEMA_V3,
        "artifact_classification": "DEVELOPMENT_TEST",
        "experiment_id": spec["experiment"]["experiment_id"],
        "scientific_specification": {"schema_version": SCIENTIFIC_SPEC_SCHEMA_V3,
            "path": "sealed/spec.json", "canonical_digest": canonical_digest(spec),
            "raw_sha256": "0" * 64},
        "treatment_digest": scientific_treatment_digest_v3(spec),
        "runtime_source_identity": spec["runtime"]["source_identity"],
        "runtime_qualification": spec["runtime"]["qualification"],
        "pre_registration_request": spec["pre_registration"]["request"],
        "pre_registration_result": spec["pre_registration"]["result"],
        "freeze_timestamp_utc": "2026-01-01T00:00:00Z",
        "historical_transition_chain": [{"step_id": f"SYNTHETIC_{i}",
            "canonical_digest": "1" * 64, "raw_sha256": "1" * 64} for i in range(5)],
        "s24c_frozen": False, "real_workload_authorization_created": False,
        "scientific_execution_commitment_created": False, "canary_started": False,
        "confirmatory_execution_started": False}
    assert parse_freeze_record_v3(freeze) == freeze
    with pytest.raises(ValueError):
        parse_freeze_record_v2(freeze)
    verify_freeze_record_bindings_v3(freeze, spec, "0" * 64, artifacts)


def test_real_gate6_and_direct_fit_capture_with_detached_replay(tmp_path: Path) -> None:
    """The real coordinator's proof must bind its ledger attempt identity."""
    repo = tmp_path / "repo"
    repo.mkdir()
    source = Path("/tmp") / f"vixana-pre14-managed-{uuid.uuid4().hex}"
    source.mkdir(mode=0o700)
    _register_test_root(source, "pre14")
    outer = runpy.run_path(str(Path(__file__).with_name("test_s24c_pre1_outer_isolation.py")))
    managed = outer["test_real_successor_child_fits_inside_inner_only_mount"]

    class StopAfterManagedFit(Exception):
        pass

    def stop_before_outer_evaluation(*_args: object, **_kwargs: object) -> None:
        raise StopAfterManagedFit

    managed.__globals__["seal_outer_evaluation_capability"] = stop_before_outer_evaluation
    monkeypatch = pytest.MonkeyPatch()
    try:
        with pytest.raises(StopAfterManagedFit):
            managed(source, monkeypatch)
        direct_root = source / "direct_case"
        direct_root.mkdir()
        direct = runpy.run_path(str(Path(__file__).with_name("test_s24c_pre11_fit_provenance.py")))
        direct["test_direct_adapter_fit_has_durable_test_only_start_and_finish"](direct_root)
        ref = capture_external_execution_root(repo, source,
            capture_mode="DEVELOPMENT_TEST_QUALIFICATION", step_id="pre14")
        census = build_physical_fit_census_v2(repo, [sealed_external_execution_source(repo, ref)])
        assert (census["total_real_physical_fits"], census["gate6_managed_fits"],
                census["test_only_direct_fits"], census["completed"]) == (2, 1, 1, 2)
        shutil.rmtree(source)
        verify_physical_fit_census_v2(census, repo)
    finally:
        monkeypatch.undo()
        if source.exists():
            shutil.rmtree(source)
        if repo.exists():
            shutil.rmtree(repo)


def test_qualification_v3_reloads_in_new_process_without_source(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    for relative in ("backend/automl/v6/synthetic.py", "backend/main.py",
                     "backend/runtime/architecture_mode.py"):
        path = repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# synthetic runtime\n")
    source = Path("/tmp") / f"vixana-pre14-restart-{uuid.uuid4().hex}"
    source.mkdir(mode=0o700)
    _register_test_root(source, "q1_r12")
    try:
        mixed = runpy.run_path(str(Path(__file__).with_name("test_s24c_pre11_fit_provenance.py")))
        mixed["test_mixed_census_gate6_completion_and_fault_terminal"](source)
        snapshot_ref = capture_external_execution_root(repo, source,
            capture_mode="DEVELOPMENT_TEST_QUALIFICATION", step_id="q1_r12")
        shutil.rmtree(source)
        census = build_physical_fit_census_v2(repo, [sealed_external_execution_source(repo, snapshot_ref)])
        runtime = build_runtime_source_manifest(repo)

        def seal(name: str, payload: dict) -> dict:
            path = repo / "sealed" / f"{name}.json"
            digest, raw = write_sealed_artifact(path, payload)
            return {"schema_version": payload["schema_version"],
                    "path": path.relative_to(repo).as_posix(),
                    "canonical_digest": payload.get("canonical_digest", digest),
                    "raw_sha256": raw}

        census_ref = seal("census", census)
        runtime_ref = seal("runtime", runtime)
        fixture = runpy.run_path(str(Path(__file__).with_name("test_s24c_pre12_qualification_v2.py")))["fixture"]
        _, artifacts = fixture()
        q = copy.deepcopy(artifacts["qualification"])
        q["schema_version"] = QUALIFICATION_SCHEMA_V3
        q["artifact_classification"] = "FINAL_RUNTIME_QUALIFICATION"
        q.update(roster_task_count=58, fresh_materialization_count=58,
                 fresh_parity_attestation_count=58, logical_request_slots=222,
                 physical_send_slots=222, resource_worker_count=50)
        q["evidence"] = {name: seal(name, {"schema_version": "vixana.v6.synthetic-evidence/1.0",
                                            "name": name})
                         for name in EVIDENCE_NAMES if name != "runtime_identity_manifest"}
        q["evidence"]["runtime_identity_manifest"] = runtime_ref
        built = build_final_runtime_qualification_v3(q, census, census_ref, runtime,
                                                       runtime_ref, repo_root=repo)
        qualification_ref = seal("qualification", built)
        subprocess.run([sys.executable, "-c",
            "import json,sys; from pathlib import Path; "
            "from backend.automl.v6.final_scientific_specification import read_scientific_reference; "
            "from backend.automl.v6.final_runtime_qualification_v3 import verify_final_runtime_qualification_v3; "
            "r=Path(sys.argv[1]); ref=json.loads(sys.argv[2]); q=read_scientific_reference(r,ref); "
            "c=read_scientific_reference(r,q['physical_fit_provenance']['census']); "
            "m=read_scientific_reference(r,q['evidence']['runtime_identity_manifest']); "
            "verify_final_runtime_qualification_v3(q,c,m,repo_root=r)",
            str(repo), json.dumps(qualification_ref)], check=True)
    finally:
        if source.exists():
            shutil.rmtree(source)
        if repo.exists():
            shutil.rmtree(repo)
