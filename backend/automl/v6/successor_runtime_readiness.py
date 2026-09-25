"""Ordinary-user verification of a root-controlled Ollama readiness receipt."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import time
import urllib.request
from pathlib import Path
from typing import Any

from .sealed_artifact import require_no_symlink_components
from .successor_model_identity import (
    build_generation_semantics_identity,
    build_model_metadata_identity,
    build_ollama_bundle_identity,
    classify_generation_environment,
)


READINESS_SCHEMA = "vixana.v6.ollama-runtime-readiness/1.0"
PRODUCTION_RECEIPT = Path("/var/lib/vixana/ollama_runtime_readiness.json")
PRODUCTION_EXECUTABLE = Path("/usr/bin/ollama")
PRODUCTION_LIBRARIES = Path("/usr/lib/ollama")


def _api(endpoint: str, body: bytes | None = None) -> dict[str, Any]:
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, request, fp, code, msg, headers, newurl):
            return None

    request = urllib.request.Request(
        f"http://127.0.0.1:11434{endpoint}", data=body,
        headers={"Content-Type": "application/json"} if body else {},
    )
    with urllib.request.build_opener(NoRedirect).open(request, timeout=5) as response:
        raw = response.read(2 * 1024 * 1024 + 1)
    if len(raw) > 2 * 1024 * 1024:
        raise ValueError("MODEL_RUNTIME_READINESS_FAILURE: metadata exceeds byte ceiling")
    value = json.loads(raw)
    if type(value) is not dict:
        raise ValueError("MODEL_RUNTIME_READINESS_FAILURE: invalid metadata")
    return value


def _process_starttime(pid: int) -> int:
    data = Path(f"/proc/{pid}/stat").read_text(encoding="ascii")
    return int(data[data.rfind(")") + 2:].split()[19])


def _main_pid() -> int:
    result = subprocess.run(
        ["/usr/bin/systemctl", "show", "ollama.service", "-p", "MainPID", "--value"],
        capture_output=True, text=True, check=True, timeout=5,
        env={"PATH": "/usr/bin:/bin", "LANG": "C"},
    )
    return int(result.stdout.strip())


def _read_root_receipt(path: Path, *, development_test_mode: bool) -> dict[str, Any]:
    if not development_test_mode and path != PRODUCTION_RECEIPT:
        raise ValueError("MODEL_RUNTIME_READINESS_FAILURE: receipt path is not fixed")
    require_no_symlink_components(path)
    directory = path.parent.stat()
    if not development_test_mode and (directory.st_uid != 0 or directory.st_mode & 0o022):
        raise ValueError("MODEL_RUNTIME_READINESS_FAILURE: untrusted receipt directory")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or (not development_test_mode and info.st_uid != 0)
                or info.st_mode & 0o022 or info.st_size > 4 * 1024 * 1024):
            raise ValueError("MODEL_RUNTIME_READINESS_FAILURE: untrusted receipt file")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            raw = stream.read(4 * 1024 * 1024 + 1)
    finally:
        os.close(fd)
    if len(raw) > 4 * 1024 * 1024:
        raise ValueError("MODEL_RUNTIME_READINESS_FAILURE: receipt too large")
    value = json.loads(raw)
    if type(value) is not dict:
        raise ValueError("MODEL_RUNTIME_READINESS_FAILURE: receipt must be an object")
    return value


def verify_model_runtime_readiness(
    path: Path, spec: dict[str, Any], *, development_test_mode: bool = False,
    recheck_api: bool = True, rehash_bundle: bool = True,
) -> dict[str, Any]:
    """Fail closed before scientific run approval; never sends a model request."""
    receipt = _read_root_receipt(Path(path), development_test_mode=development_test_mode)
    policy = spec["model_runtime_readiness_policy"]
    now = int(time.time())
    if (receipt.get("schema_version") != READINESS_SCHEMA
            or receipt.get("attestor_sha256") != policy["attestor_sha256"]
            or type(receipt.get("observed_unix_seconds")) is not int
            or not 0 <= now - receipt["observed_unix_seconds"] <= policy["max_age_seconds"]
            or receipt.get("boot_id") != Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
            or receipt.get("service") != "ollama.service"
            or receipt.get("listener") != "127.0.0.1:11434"
            or receipt.get("executable") != str(PRODUCTION_EXECUTABLE)):
        raise ValueError("MODEL_RUNTIME_READINESS_FAILURE: provenance or freshness mismatch")
    pid = receipt.get("pid")
    if (type(pid) is not int or pid <= 1 or receipt.get("listener_pid") != pid
            or _main_pid() != pid or _process_starttime(pid) != receipt.get("process_starttime_ticks")):
        raise ValueError("MODEL_RUNTIME_READINESS_FAILURE: process identity changed")
    if (receipt.get("server_version") != spec["server_version"]
            or receipt.get("model_name") != spec["model"]["name"]
            or receipt.get("model_digest") != spec["model"]["digest"]
            or receipt.get("behavior_environment") != {}):
        raise ValueError("MODEL_RUNTIME_READINESS_FAILURE: model, server or environment drift")
    # The privileged attestor binds /proc/PID/exe and listener ownership. An
    # ordinary process cannot repeat those privileged observations.
    if receipt.get("running_executable_sha256") != next(
        (row.get("sha256") for row in receipt.get("bundle_files", [])
         if row.get("path") == "bin/ollama"), None
    ):
        raise ValueError("MODEL_RUNTIME_READINESS_FAILURE: executable bundle mismatch")
    metadata = build_model_metadata_identity(
        receipt["model_name"], receipt["model_digest"], receipt["model_show"],
    )
    if metadata["canonical_digest"] != spec["model_metadata_identity"]:
        raise ValueError("MODEL_RUNTIME_READINESS_FAILURE: model metadata drift")
    if not development_test_mode and (not rehash_bundle or not recheck_api):
        raise ValueError("MODEL_RUNTIME_READINESS_FAILURE: production rechecks required")
    if rehash_bundle:
        bundle = build_ollama_bundle_identity(PRODUCTION_EXECUTABLE, PRODUCTION_LIBRARIES)
        if (bundle["files"] != receipt.get("bundle_files")
                or bundle["symlinks"] != receipt.get("bundle_symlinks")
                or bundle["canonical_digest"] != spec["ollama_runtime_bundle_identity"]):
            raise ValueError("MODEL_RUNTIME_READINESS_FAILURE: runtime bundle drift")
        bundle_digest = bundle["canonical_digest"]
    else:
        if not development_test_mode:
            raise ValueError("MODEL_RUNTIME_READINESS_FAILURE: bundle rehash required")
        from .canonical import canonical_digest
        bundle_digest = canonical_digest({
            "schema_version": "vixana.v6.ollama-runtime-bundle/1.0",
            "files": receipt["bundle_files"], "symlinks": receipt["bundle_symlinks"],
        })
        if bundle_digest != spec["ollama_runtime_bundle_identity"]:
            raise ValueError("MODEL_RUNTIME_READINESS_FAILURE: bundle identity mismatch")
    semantics = build_generation_semantics_identity(
        model_name=spec["model"]["name"], model_digest=spec["model"]["digest"],
        model_metadata_digest=metadata["canonical_digest"],
        runtime_bundle_digest=bundle_digest,
        server_version=receipt["server_version"],
        tokenizer_identity=spec["tokenizer"]["identity"],
        format_schema_digest=spec["model"]["generation_options"]["format_schema_digest"],
        options={key: value for key, value in spec["model"]["generation_options"].items()
                 if key not in {"stream", "format_schema_digest"}},
        expected_environment={"OLLAMA_*": {}},
    )
    if semantics["canonical_digest"] != spec["model_generation_semantics_identity"]:
        raise ValueError("MODEL_RUNTIME_READINESS_FAILURE: generation semantics drift")
    if recheck_api:
        if _api("/api/version").get("version") != receipt["server_version"]:
            raise ValueError("MODEL_RUNTIME_READINESS_FAILURE: server version changed")
        tags = _api("/api/tags").get("models", [])
        matches = [row for row in tags if row.get("name") == receipt["model_name"]]
        if len(matches) != 1 or matches[0].get("digest") != receipt["model_digest"]:
            raise ValueError("MODEL_RUNTIME_READINESS_FAILURE: model tag drift")
        show = _api("/api/show", json.dumps({"name": receipt["model_name"]}).encode("utf-8"))
        if build_model_metadata_identity(receipt["model_name"], receipt["model_digest"], show)["canonical_digest"] != metadata["canonical_digest"]:
            raise ValueError("MODEL_RUNTIME_READINESS_FAILURE: /api/show drift")
    return receipt
