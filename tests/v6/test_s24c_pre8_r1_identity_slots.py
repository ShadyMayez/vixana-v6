"""PRE8-R1 regressions: stable Ollama identity and exact prospective slots."""

from __future__ import annotations

import copy
import json
import time
from pathlib import Path

import pytest
import shutil


@pytest.fixture(autouse=True)
def cleanup_pre8_scratch(tmp_path: Path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.successor_model_identity import (
    build_ollama_bundle_identity,
    build_model_metadata_identity,
    build_generation_semantics_identity,
    classify_generation_environment,
)
from backend.automl.v6.successor_request_slots import (
    build_request_slots,
    validate_request_slots,
    RequestSlotAuthority,
)
from backend.automl.v6.successor_runtime_readiness import verify_model_runtime_readiness


def test_bundle_hashes_regular_files_and_symlink_targets_without_external_paths(tmp_path: Path) -> None:
    exe = tmp_path / "ollama"
    exe.write_bytes(b"server")
    bundle = tmp_path / "lib"
    bundle.mkdir()
    (bundle / "backend.so.1").write_bytes(b"backend")
    (bundle / "backend.so").symlink_to("backend.so.1")
    identity = build_ollama_bundle_identity(exe, bundle)
    assert identity["schema_version"] == "vixana.v6.ollama-runtime-bundle/1.0"
    assert [row["path"] for row in identity["files"]] == ["ollama", "lib/backend.so.1"]
    assert identity["symlinks"] == [{"path": "lib/backend.so", "target": "backend.so.1"}]
    old = identity["canonical_digest"]
    (bundle / "backend.so.1").write_bytes(b"changed")
    assert build_ollama_bundle_identity(exe, bundle)["canonical_digest"] != old
    (bundle / "escape.so").symlink_to(exe)
    with pytest.raises(ValueError, match="symlink"):
        build_ollama_bundle_identity(exe, bundle)


def test_model_metadata_preserves_absent_parameters_and_template_drift() -> None:
    show = {"template": "abc", "system": "system", "details": {}, "model_info": {},
            "modelfile": "FROM blob", "capabilities": ["completion"]}
    first = build_model_metadata_identity("model", "a" * 64, show)
    assert first["parameters_present"] is False
    assert first["canonical_digest"] != build_model_metadata_identity(
        "model", "a" * 64, {**show, "parameters": ""}
    )["canonical_digest"]
    assert first["canonical_digest"] != build_model_metadata_identity(
        "model", "a" * 64, {**show, "template": "changed"}
    )["canonical_digest"]


def test_generation_semantics_has_no_implicit_unbound_defaults() -> None:
    identity = build_generation_semantics_identity(
        model_name="model", model_digest="a" * 64,
        model_metadata_digest="b" * 64, runtime_bundle_digest="c" * 64,
        server_version="0.24.0", tokenizer_identity="d" * 64,
        format_schema_digest="e" * 64,
        options={"seed": 20260922, "num_ctx": 8192, "temperature": 0.0,
                 "top_p": 1.0, "top_k": 1, "num_predict": 2048},
        expected_environment={"OLLAMA_*": {}},
    )
    assert identity["schema_version"] == "vixana.v6.model-generation-semantics/1.0"
    assert identity["explicit_options"]["num_ctx"] == 8192
    assert identity["stream"] is False
    assert identity["request_schema"] == "ollama.api.generate/0.24.0"


def test_environment_identity_excludes_volatile_systemd_values() -> None:
    assert classify_generation_environment({
        "INVOCATION_ID": "volatile", "SYSTEMD_EXEC_PID": "123",
        "OLLAMA_NUM_PARALLEL": "2", "CUDA_VISIBLE_DEVICES": "0",
    }) == {"CUDA_VISIBLE_DEVICES": "0", "OLLAMA_NUM_PARALLEL": "2"}


def test_exact_request_and_send_slots_reject_wrong_membership_and_cross_task() -> None:
    spec = "a" * 64
    slots = build_request_slots(spec, "experiment", [15, 29], [15], max_ordinal=6)
    assert len(slots["logical"]) == len(slots["physical"]) == 6
    assert slots["repair"] == []
    validate_request_slots(slots, spec, "experiment", [15, 29], [15], 6)
    wrong = copy.deepcopy(slots)
    wrong["logical"][0]["slot_id"] = "0" * 64
    with pytest.raises(ValueError, match="exact"):
        validate_request_slots(wrong, spec, "experiment", [15, 29], [15], 6)
    for section in ("logical", "physical"):
        subset = copy.deepcopy(slots)
        subset[section].pop()
        with pytest.raises(ValueError, match="exact"):
            validate_request_slots(subset, spec, "experiment", [15, 29], [15], 6)
    authority = RequestSlotAuthority(slots)
    logical = slots["logical"][0]
    physical = slots["physical"][0]
    authority.require_logical(logical["slot_id"], task_id=15, ordinal=1)
    authority.require_physical(physical["slot_id"], task_id=15, ordinal=1, logical_slot_id=logical["slot_id"])
    with pytest.raises(ValueError, match="consumed"):
        authority.require_physical(physical["slot_id"], task_id=15, ordinal=1, logical_slot_id=logical["slot_id"])
    with pytest.raises(ValueError, match="task"):
        authority.require_logical(slots["logical"][1]["slot_id"], task_id=29, ordinal=2)
    with pytest.raises(ValueError, match="unregistered"):
        authority.require_logical("0" * 64, task_id=15, ordinal=1)
    forged = copy.deepcopy(slots)
    forged["physical"][0]["arm"] = "ARM2"
    with pytest.raises(ValueError, match="forged"):
        RequestSlotAuthority(forged)


def test_exact_slots_reject_superset_duplicate_and_changed_spec() -> None:
    slots = build_request_slots("a" * 64, "experiment", [15], [15])
    for section in ("logical", "physical"):
        extra = copy.deepcopy(slots)
        extra[section].append(copy.deepcopy(extra[section][0]))
        with pytest.raises(ValueError, match="exact"):
            validate_request_slots(extra, "a" * 64, "experiment", [15], [15])
    with pytest.raises(ValueError, match="exact"):
        validate_request_slots(slots, "b" * 64, "experiment", [15], [15])


@pytest.fixture
def synthetic_readiness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, dict, dict]:
    monkeypatch.setattr("backend.automl.v6.successor_runtime_readiness._main_pid", lambda: 123)
    monkeypatch.setattr("backend.automl.v6.successor_runtime_readiness._process_starttime", lambda _pid: 456)
    show = {"template": "template", "system": "system", "details": {}, "model_info": {},
            "modelfile": "FROM blob", "capabilities": ["completion"]}
    metadata = build_model_metadata_identity("model", "a" * 64, show)
    files = [{"path": "bin/ollama", "sha256": "b" * 64}]
    bundle_digest = canonical_digest({
        "schema_version": "vixana.v6.ollama-runtime-bundle/1.0", "files": files, "symlinks": [],
    })
    options = {"seed": 20260922, "num_ctx": 8192, "temperature": 0.0,
               "top_p": 1.0, "top_k": 1, "num_predict": 2048}
    semantics = build_generation_semantics_identity(
        model_name="model", model_digest="a" * 64,
        model_metadata_digest=metadata["canonical_digest"],
        runtime_bundle_digest=bundle_digest, server_version="0.24.0",
        tokenizer_identity="c" * 64, format_schema_digest="d" * 64,
        options=options, expected_environment={"OLLAMA_*": {}},
    )
    spec = {
        "model_runtime_readiness_policy": {"attestor_sha256": "e" * 64, "max_age_seconds": 60},
        "server_version": "0.24.0", "model": {
            "name": "model", "digest": "a" * 64,
            "generation_options": {**options, "stream": False, "format_schema_digest": "d" * 64},
        },
        "tokenizer": {"identity": "c" * 64},
        "model_metadata_identity": metadata["canonical_digest"],
        "ollama_runtime_bundle_identity": bundle_digest,
        "model_generation_semantics_identity": semantics["canonical_digest"],
    }
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    receipt = {
        "schema_version": "vixana.v6.ollama-runtime-readiness/1.0",
        "attestor_sha256": "e" * 64, "observed_unix_seconds": int(time.time()),
        "boot_id": boot, "service": "ollama.service", "pid": 123,
        "process_starttime_ticks": 456, "listener": "127.0.0.1:11434",
        "listener_pid": 123, "executable": "/usr/bin/ollama",
        "running_executable_sha256": "b" * 64,
        "bundle_files": files, "bundle_symlinks": [],
        "server_version": "0.24.0", "model_name": "model",
        "model_digest": "a" * 64, "model_show": show,
        "behavior_environment": {},
    }
    path = tmp_path / "receipt.json"
    path.write_text(json.dumps(receipt))
    return path, spec, receipt


def test_readiness_verifies_synthetic_receipt(synthetic_readiness: tuple[Path, dict, dict]) -> None:
    path, spec, _ = synthetic_readiness
    assert verify_model_runtime_readiness(
        path, spec, development_test_mode=True, recheck_api=False, rehash_bundle=False,
    )["pid"] == 123


@pytest.mark.parametrize("field,bad", [
    ("attestor_sha256", "0" * 64),
    ("boot_id", "wrong"),
    ("listener_pid", 321),
    ("process_starttime_ticks", 999),
    ("model_digest", "0" * 64),
    ("server_version", "0.23.0"),
    ("behavior_environment", {"OLLAMA_NUM_PARALLEL": "2"}),
    ("running_executable_sha256", "0" * 64),
    ("observed_unix_seconds", 0),
])
def test_readiness_rejects_stale_or_changed_host_fact(
    synthetic_readiness: tuple[Path, dict, dict], field: str, bad: object,
) -> None:
    path, spec, receipt = synthetic_readiness
    receipt[field] = bad
    path.write_text(json.dumps(receipt))
    with pytest.raises(ValueError, match="MODEL_RUNTIME_READINESS_FAILURE"):
        verify_model_runtime_readiness(
            path, spec, development_test_mode=True, recheck_api=False, rehash_bundle=False,
        )


def test_readiness_rejects_model_template_drift(synthetic_readiness: tuple[Path, dict, dict]) -> None:
    path, spec, receipt = synthetic_readiness
    receipt["model_show"]["template"] = "changed"
    path.write_text(json.dumps(receipt))
    with pytest.raises(ValueError, match="metadata drift"):
        verify_model_runtime_readiness(
            path, spec, development_test_mode=True, recheck_api=False, rehash_bundle=False,
        )
