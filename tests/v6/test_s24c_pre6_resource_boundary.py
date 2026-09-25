"""PRE6 regression for sealed scientific input and transient cache accounting."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from backend.automl.v6.gate6_resources import ResourceExecutionPolicy
from backend.automl.v6.gate6_worker import _measure_cache_bytes


def test_scientific_input_has_an_explicit_versioned_ceiling() -> None:
    old = ResourceExecutionPolicy.default_policy()
    revised = replace(
        old, max_input_materialization_bytes=700 * 1024 * 1024,
        max_control_bundle_bytes=32 * 1024 * 1024,
        policy_version="2.0.0",
        schema_version="vixana.v6.resource-execution-policy/2.0",
    )
    assert revised.max_input_materialization_bytes == 700 * 1024 * 1024
    assert revised.max_control_bundle_bytes == 32 * 1024 * 1024
    assert revised.digest != old.digest
    assert revised.schema_version.endswith("/2.0")
    with pytest.raises(ValueError, match="input materialization"):
        replace(revised, max_input_materialization_bytes=0)
    with pytest.raises(ValueError, match="control bundle"):
        replace(revised, max_control_bundle_bytes=0)


def test_sealed_large_input_is_excluded_from_transient_cache(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    sealed_input = workspace / "search.arrow"
    with sealed_input.open("wb") as stream:
        stream.truncate(619_314_330)
    scratch = workspace / "scratch.tmp"
    scratch.write_bytes(b"x" * 127)
    artifact = workspace / "model.bin"
    artifact.write_bytes(b"model")
    assert _measure_cache_bytes(workspace, artifact) == 619_314_457
    assert _measure_cache_bytes(
        workspace, artifact, excluded_paths=(sealed_input,),
    ) == 127
    with pytest.raises(ValueError, match="outside"):
        _measure_cache_bytes(workspace, artifact, excluded_paths=(tmp_path / "elsewhere",))


def test_task168337_reproduced_arrow_has_expected_scientific_shape() -> None:
    root = Path(__file__).resolve().parents[2]
    probe = root / "backend/outputs/successor_preparation/pre6_resource/task_168337_reproduction"
    if not probe.is_dir():
        pytest.skip("PRE6 forensic artifact absent")
    proof = json.loads((probe / "scope_proof.json").read_text())
    assert (probe / "search.arrow").stat().st_size == 619_314_330
    assert proof["scoped_arrow_sha256"] == "a4cbf6713b842fbb54fff5024e6298f03abf8c3ec796fe5600bedd23458ff83c"
    assert proof["inner_row_count"] == 18_000
    assert proof["outer_rows_in_scoped_artifact"] == 0
