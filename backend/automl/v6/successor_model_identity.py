"""Stable, non-generative Ollama model and installed-runtime identities."""

from __future__ import annotations

import hashlib
import os
import stat
from pathlib import Path
from typing import Any, Mapping

from .canonical import canonical_digest


BUNDLE_SCHEMA = "vixana.v6.ollama-runtime-bundle/1.0"
METADATA_SCHEMA = "vixana.v6.ollama-model-metadata/1.0"
SEMANTICS_SCHEMA = "vixana.v6.model-generation-semantics/1.0"
EXPLICIT_OPTION_KEYS = frozenset({
    "seed", "num_ctx", "temperature", "top_p", "top_k", "num_predict",
})


def _hash_regular_file(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"bundle file is not regular: {path}")
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError(f"bundle file changed type: {path}")
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            sha.update(block)
    return sha.hexdigest()


def build_ollama_bundle_identity(executable: Path, library_root: Path | None) -> dict[str, Any]:
    """Hash the installed Ollama binary and all Ollama-owned backend files.

    Symbolic links are included as exact relative link targets. The file root
    and executable are supplied explicitly for fixture testing; production
    policy pins them to /usr/bin/ollama and /usr/lib/ollama.
    """
    executable = Path(executable).absolute()
    if executable.is_symlink():
        raise ValueError("bundle executable cannot be a symlink")
    root = (Path(os.path.commonpath((str(executable), str(Path(library_root).absolute()))))
            if library_root is not None else executable.parent.parent)
    files = [{"path": executable.relative_to(root).as_posix(), "sha256": _hash_regular_file(executable)}]
    symlinks: list[dict[str, str]] = []
    if library_root is not None:
        library = Path(library_root).absolute()
        if library.is_symlink() or not library.is_dir():
            raise ValueError("bundle library root missing or symlinked")
        for path in sorted(library.rglob("*")):
            if path.is_symlink():
                target = os.readlink(path)
                if Path(target).is_absolute() or not (path.parent / target).resolve().is_relative_to(library):
                    raise ValueError("bundle symlink escapes library root")
                if not path.resolve().is_file():
                    raise ValueError("bundle symlink target is not a file")
                symlinks.append({"path": path.relative_to(root).as_posix(), "target": target})
            elif path.is_file():
                files.append({"path": path.relative_to(root).as_posix(), "sha256": _hash_regular_file(path)})
            elif not path.is_dir():
                raise ValueError("unsupported bundle entry")
    payload = {"schema_version": BUNDLE_SCHEMA, "files": files, "symlinks": symlinks}
    return {**payload, "canonical_digest": canonical_digest(payload)}


def build_model_metadata_identity(
    model_name: str, model_digest: str, show: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind behavior-bearing /api/show fields; distinguish absent parameters."""
    if not model_name or len(model_digest) != 64:
        raise ValueError("complete model identity required")
    required = ("template", "system", "details", "model_info", "modelfile", "capabilities")
    if any(name not in show for name in required):
        raise ValueError("incomplete model metadata")
    payload = {
        "schema_version": METADATA_SCHEMA,
        "model_name": model_name,
        "model_digest": model_digest,
        "show_fields": {name: show[name] for name in required},
        "parameters_present": "parameters" in show,
    }
    if "parameters" in show:
        payload["parameters"] = show["parameters"]
    return {**payload, "canonical_digest": canonical_digest(payload)}


def classify_generation_environment(env: Mapping[str, str]) -> dict[str, Any]:
    """Capture only behavior-relevant overrides, excluding systemd ephemera."""
    names = {
        name for name in env if name.startswith("OLLAMA_")
        or name in {"CUDA_VISIBLE_DEVICES", "HIP_VISIBLE_DEVICES", "ROCR_VISIBLE_DEVICES", "GGML_VK_VISIBLE_DEVICES"}
    }
    return {name: env[name] for name in sorted(names)}


def build_generation_semantics_identity(
    *, model_name: str, model_digest: str, model_metadata_digest: str,
    runtime_bundle_digest: str, server_version: str, tokenizer_identity: str,
    format_schema_digest: str, options: Mapping[str, Any],
    expected_environment: Mapping[str, Any],
) -> dict[str, Any]:
    if set(options) != EXPLICIT_OPTION_KEYS:
        raise ValueError("exact six qualified generation options required")
    for value in (model_digest, model_metadata_digest, runtime_bundle_digest,
                  tokenizer_identity, format_schema_digest):
        if type(value) is not str or len(value) != 64:
            raise ValueError("complete generation identity digest required")
    if not model_name or not server_version:
        raise ValueError("model and server version required")
    payload = {
        "schema_version": SEMANTICS_SCHEMA,
        "model_name": model_name,
        "model_digest": model_digest,
        "model_metadata_digest": model_metadata_digest,
        "runtime_bundle_digest": runtime_bundle_digest,
        "server_version": server_version,
        "request_schema": f"ollama.api.generate/{server_version}",
        "tokenizer_identity": tokenizer_identity,
        "format_schema_digest": format_schema_digest,
        "explicit_options": dict(options),
        "stream": False,
        "expected_environment": dict(expected_environment),
    }
    return {**payload, "canonical_digest": canonical_digest(payload)}
