from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess

import pytest

from backend.accuracy.active_path_policy import scan_active_production_paths
from backend.brain.v5 import v6_arms
from backend.obsidian_memory import ObsidianMemory
from backend.runtime_paths import OperationalPathError, load_operational_paths
from backend.session_containers import SessionContainerManager, SessionProject


REPO = Path(v6_arms.__file__).resolve().parents[3]
PROVENANCE = REPO / "docs/accuracy/phase0_provenance_manifest.json"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _canonical_sha256(value: object) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def test_operational_paths_are_manifest_bound_and_cwd_independent(monkeypatch, tmp_path):
    paths = load_operational_paths(repo_root=REPO)
    expected = (
        paths.classification_dataset,
        paths.regression_dataset,
        paths.output_root,
        paths.obsidian_vault,
        paths.browser_worker_python,
    )
    assert all(path.is_absolute() for path in expected)
    assert paths.classification_dataset == (REPO / "test/nada test/train.csv").resolve()
    assert paths.regression_dataset == (REPO / "docs/v6/fixtures/v6_regression_study.csv").resolve()

    monkeypatch.chdir(tmp_path)
    reloaded = load_operational_paths(repo_root=REPO)
    assert expected == (
        reloaded.classification_dataset,
        reloaded.regression_dataset,
        reloaded.output_root,
        reloaded.obsidian_vault,
        reloaded.browser_worker_python,
    )


def test_operational_path_overrides_are_explicit_and_invalid_manifests_fail_closed(tmp_path):
    override = tmp_path / "external-output"
    paths = load_operational_paths(repo_root=REPO, environ={"VIXANA_OUTPUT_ROOT": str(override)})
    assert paths.output_root == override.resolve()

    invalid = tmp_path / "invalid.json"
    invalid.write_text('{"schema_version":"wrong","paths":{},"container_paths":{}}', encoding="utf-8")
    with pytest.raises(OperationalPathError, match="unsupported operational path schema"):
        load_operational_paths(repo_root=REPO, manifest_path=invalid, environ={})


def test_all_active_operational_sources_are_free_of_owner_home_paths():
    scan = scan_active_production_paths(REPO)
    assert len(scan.discovered_sources) >= 450
    assert scan.findings == ()
    assert len(scan.excluded_sources) == 1
    assert set(scan.excluded_sources.values()) == {
        "immutable executable evidence snapshot with the frozen marker and no production importer"
    }
    for relative_path in scan.excluded_sources:
        assert (REPO / relative_path).read_text(encoding="utf-8").startswith(
            '"""⛔ FROZEN SNAPSHOT — DO NOT EDIT, DO NOT TIDY, DO NOT DELETE.'
        )


def test_new_active_production_source_is_discovered_without_registration(tmp_path):
    backend = tmp_path / "backend" / "new_package"
    backend.mkdir(parents=True)
    new_source = backend / "arbitrary_new_module.py"
    new_source.write_text('DATA = "/home/shady/new-unregistered-source.csv"\n', encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "ignored.py").write_text(
        'DATA = "/home/shady/test-fixture.csv"\n', encoding="utf-8"
    )
    generated = tmp_path / "backend" / "outputs"
    generated.mkdir()
    (generated / "ignored.py").write_text(
        'DATA = "/home/shady/generated.csv"\n', encoding="utf-8"
    )

    scan = scan_active_production_paths(tmp_path)
    assert scan.discovered_sources == ("backend/new_package/arbitrary_new_module.py",)
    assert [(item.path, item.line) for item in scan.findings] == [
        ("backend/new_package/arbitrary_new_module.py", 1)
    ]


def test_phase0_provenance_digests_bind_data_features_splits_environment_and_seeds():
    manifest = json.loads(PROVENANCE.read_text(encoding="utf-8"))
    assert manifest["protected_data_policy"]["v6_entitlement"] == "CONSUMED_NON_RESETTABLE"
    assert manifest["protected_data_policy"]["confirmation_or_terminal_access_authorized"] is False

    assert _sha256(REPO / manifest["operational_paths"]["path"]) == manifest["operational_paths"]["sha256"]
    for study in manifest["studies"].values():
        dataset_path = REPO / study["dataset"]["path"]
        assert _sha256(dataset_path) == study["dataset"]["sha256"]
        assert dataset_path.stat().st_size == study["dataset"]["byte_size"]
        assert _canonical_sha256(study["feature_contract"]["ordered_raw_features"]) == study["feature_contract"]["sha256"]
        custody_path = REPO / study["split_contract"]["custody_path"]
        assert _sha256(custody_path) == study["split_contract"]["custody_sha256"]
        custody = json.loads(custody_path.read_text(encoding="utf-8"))
        assert custody["search"]["membership_digest"] == study["split_contract"]["search_membership_digest"]
        assert study["split_contract"]["development_diagnostic"]["n_splits"] == v6_arms._FOLD_COUNT
        assert study["split_contract"]["development_diagnostic"]["random_state"] == v6_arms._SEED

    assert _canonical_sha256(list(v6_arms._CANDIDATE_SPACE)) == manifest["candidate_space"]["sha256"]
    assert v6_arms._CANDIDATE_SPACE_VERSION == manifest["candidate_space"]["version"]
    assert _canonical_sha256(manifest["seeds"]["values"]) == manifest["seeds"]["sha256"]
    assert v6_arms._SEED == manifest["seeds"]["values"]["model_seed"]
    dependency_lock = manifest["environment"]["dependency_lock"]
    assert _sha256(REPO / dependency_lock["path"]) == dependency_lock["sha256"]
    assert platform.python_version() == manifest["environment"]["python_version"]


def test_v6_sources_use_the_manifest_and_remain_search_custody_bound(monkeypatch, tmp_path):
    from backend.studies import load_study_spec

    paths = load_operational_paths(repo_root=REPO)
    cls_source = load_study_spec("v6_cls", repo_root=REPO).source_path
    reg_source = load_study_spec("v6_reg", repo_root=REPO).source_path
    assert cls_source == paths.classification_dataset
    assert reg_source == paths.regression_dataset
    assert all(
        path.is_file() and os.access(path, os.R_OK)
        for path in (cls_source, reg_source)
    )

    expected = (cls_source.resolve(), reg_source.resolve())
    monkeypatch.chdir(tmp_path)
    assert (cls_source.resolve(), reg_source.resolve()) == expected
    for study in v6_arms._STUDIES:
        row_ids, identity_digest, sealed = v6_arms._load_custody_membership(study)
        assert row_ids
        assert len(identity_digest) == 64
        assert all(
            item["sealed"] is True and set(item) == {"sealed", "count", "content_digest"}
            for item in sealed.values()
        )
        dry_run = v6_arms.run_development_arm(arm="A_deterministic", study=study, dry_run=True)
        assert dry_run.protected_rows_received == 0
        assert dry_run.search_identities_received == row_ids
        assert dry_run.identity_digest == identity_digest
        assert dry_run.finalist["search_score"] is None


def test_default_obsidian_path_is_runtime_configured(monkeypatch, tmp_path):
    vault = tmp_path / "agent-memory"
    monkeypatch.setenv("VIXANA_OBSIDIAN_VAULT_DIR", str(vault))
    assert ObsidianMemory().vault_dir == vault


def test_session_container_mount_and_worker_environment_share_one_configured_vault(monkeypatch, tmp_path):
    container_vault = "/app/test-agent-memory"
    monkeypatch.setenv("VIXANA_CONTAINER_OBSIDIAN_DIR", container_vault)
    manager = SessionContainerManager(
        root_dir=REPO,
        db_path=tmp_path / "sessions.db",
        workspace_root=tmp_path / "sessions",
    )
    project = SessionProject(
        project_id="project_portability",
        container_name="vixana-project-portability",
        host_port=18765,
        workspace_path=str(tmp_path / "sessions/project_portability"),
        status="created",
        created_at="2026-08-19T00:00:00+00:00",
        updated_at="2026-08-19T00:00:00+00:00",
    )
    calls: list[list[str]] = []

    def fake_docker(args: list[str], *, check: bool):
        calls.append(args)
        return subprocess.CompletedProcess(["docker", *args], 0, "container-id", "")

    monkeypatch.setattr(manager, "_run_docker", fake_docker)
    monkeypatch.setattr(manager, "health", lambda _project: {"healthy": True})
    monkeypatch.setattr(manager, "_update_project", lambda *_args, **_kwargs: None)
    manager._start_container(project)

    run_command = next(args for args in calls if args and args[0] == "run")
    assert f"VIXANA_OBSIDIAN_VAULT_DIR={container_vault}" in run_command
    assert f"{Path(project.workspace_path) / 'obsidian'}:{container_vault}" in run_command
