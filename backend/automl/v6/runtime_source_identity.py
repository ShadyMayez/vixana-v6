"""Reviewable source identity for a future Gate 6 successor runtime."""

from __future__ import annotations

import hashlib
import importlib.metadata
import platform
import sys
from pathlib import Path
from typing import Iterable

from .canonical import canonical_digest


class SourceIdentityFailure(RuntimeError):
    """A runtime identity could not be calculated exactly."""


CRITICAL_DEPENDENCIES = (
    "catboost", "numpy", "pandas", "pyarrow", "scikit-learn", "scipy",
)


def _production_paths(root: Path) -> tuple[str, ...]:
    """Include every V6 production module plus dispatch files; no UI paths."""
    v6 = root / "backend" / "automl" / "v6"
    if not v6.is_dir():
        raise SourceIdentityFailure(f"missing V6 production directory: {v6}")
    paths = [str(path.relative_to(root)) for path in v6.glob("*.py")]
    paths.extend(("backend/main.py", "backend/runtime/architecture_mode.py"))
    return tuple(sorted(paths))


def _file_digest(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        raise SourceIdentityFailure(f"cannot hash source file: {path}") from exc
    return digest.hexdigest()


def build_runtime_source_manifest(
    repo_root: Path,
    file_paths: Iterable[str] | None = None,
) -> dict[str, object]:
    """Return an ordered, canonical manifest without depending on Git status."""
    root = Path(repo_root).resolve(strict=True)
    selected = tuple(file_paths) if file_paths is not None else _production_paths(root)
    if not selected or len(selected) != len(set(selected)):
        raise SourceIdentityFailure("source identity requires unique production files")
    files: list[dict[str, str]] = []
    for rel in sorted(selected):
        relative = Path(rel)
        if relative.is_absolute() or ".." in relative.parts or not rel.endswith(".py"):
            raise SourceIdentityFailure(f"unsafe source path: {rel}")
        path = root / relative
        if not path.is_file() or path.is_symlink():
            raise SourceIdentityFailure(f"missing or symlinked source file: {rel}")
        files.append({"path": rel, "raw_sha256": _file_digest(path)})
    try:
        dependencies = {name: importlib.metadata.version(name) for name in CRITICAL_DEPENDENCIES}
    except importlib.metadata.PackageNotFoundError as exc:
        raise SourceIdentityFailure(f"missing critical runtime dependency: {exc}") from exc
    payload: dict[str, object] = {
        "schema_version": "vixana.v6.runtime-source-identity-manifest/2.0",
        "files": files,
        "python_implementation": platform.python_implementation(),
        "python_version": sys.version.split()[0],
        "critical_dependencies": dependencies,
        "worker_reference_schema": "vixana.v6.worker-control-reference-bundle/2.0",
        "feature_identity_schema": "vixana.v6.feature-identity/1.0",
        "successor_prompt_builder_schema": "vixana.v6.successor-arm3-prompt/1.0",
        "successor_context_projection_schema": "vixana.v6.successor-context-projection/1.0",
        "successor_isolation_source_path": "backend/automl/v6/successor_isolation.py",
        "successor_runner_source_path": "backend/automl/v6/successor_runner.py",
        "materializer_identity": "vixana.v6.materializer.arrow_ipc/1.0",
        "transport_source_path": "backend/automl/v6/agent_transport.py",
        "statistics_source_path": "backend/automl/v6/gate6_statistics.py",
    }
    return {**payload, "canonical_digest": canonical_digest(payload)}
