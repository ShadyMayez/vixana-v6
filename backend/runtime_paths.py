"""Typed, deployment-independent resolution of Vixana operational paths."""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import Mapping

from backend.studies.study_spec import StudySpecError, load_study_spec


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST_PATH = REPO_ROOT / "backend" / "config" / "operational_paths.json"
_SCHEMA_VERSION = "vixana.operational-paths.1"
_LEGACY_STUDY_PATHS = {
    "v6_cls": ("VIXANA_CLASSIFICATION_DATASET", "classification_dataset"),
    "v6_reg": ("VIXANA_REGRESSION_DATASET", "regression_dataset"),
}


class OperationalPathError(ValueError):
    """The operational path manifest is absent, malformed, or unsafe."""


@dataclass(frozen=True)
class OperationalPaths:
    repo_root: Path
    manifest_path: Path
    output_root: Path
    obsidian_vault: Path
    browser_worker_python: Path
    container_obsidian_vault: str
    _legacy_study_sources: Mapping[str, tuple[str, Path]] = field(repr=False)

    def study_source(self, study_id: str) -> Path:
        try:
            spec = load_study_spec(study_id, repo_root=self.repo_root)
        except StudySpecError as exc:
            raise OperationalPathError(
                f"study source resolution failed for {study_id!r}: {exc}"
            ) from exc

        legacy = self._legacy_study_sources.get(study_id)
        if legacy is not None:
            legacy_value, legacy_path = legacy
            if legacy_path != spec.source_path:
                manifest_value = spec.source_path.relative_to(self.repo_root).as_posix()
                raise OperationalPathError(
                    f"legacy dataset path drift for study {study_id!r}: "
                    f"legacy value {legacy_value!r}; manifest source_path {manifest_value!r}"
                )
        return spec.source_path

    @property
    def classification_dataset(self) -> Path:
        return self.study_source("v6_cls")

    @property
    def regression_dataset(self) -> Path:
        return self.study_source("v6_reg")

    def output_for(self, run_name: str) -> Path:
        candidate = Path(run_name)
        if not run_name or candidate.is_absolute() or len(candidate.parts) != 1 or run_name in {".", ".."}:
            raise OperationalPathError(f"run name must be one safe path component: {run_name!r}")
        return self.output_root / run_name


def _required_string(mapping: object, key: str, section: str) -> str:
    if not isinstance(mapping, dict):
        raise OperationalPathError(f"operational manifest section {section!r} must be an object")
    value = mapping.get(key)
    if not isinstance(value, str) or not value.strip():
        raise OperationalPathError(f"operational manifest {section}.{key} must be a non-empty string")
    return value.strip()


def _host_path(value: str, repo_root: Path, *, resolve_symlinks: bool = True) -> Path:
    path = Path(value)
    if not path.is_absolute():
        path = repo_root / path
    if resolve_symlinks:
        return path.resolve()
    # Normalise ".." and "." without dereferencing symlinks.  A virtualenv's
    # bin/python is a symlink to the base interpreter; resolving it yields the
    # base interpreter, whose sys.prefix then points outside the venv, so none
    # of the venv's site-packages are importable.  A venv must be invoked
    # through its own bin/ path for its dependencies to load.
    return Path(os.path.normpath(str(path)))


def load_operational_paths(
    *,
    manifest_path: str | Path | None = None,
    environ: Mapping[str, str] | None = None,
    repo_root: str | Path | None = None,
) -> OperationalPaths:
    """Load the versioned path manifest with explicit environment overrides.

    Relative values are anchored to the executing checkout, never the current
    working directory. Environment overrides are deployment configuration; no
    username or checkout location is embedded in production code.
    """

    env = os.environ if environ is None else environ
    root = Path(repo_root).resolve() if repo_root is not None else REPO_ROOT
    selected_manifest = manifest_path or env.get("VIXANA_OPERATIONAL_PATHS_MANIFEST")
    manifest = _host_path(str(selected_manifest), root) if selected_manifest else root / "backend/config/operational_paths.json"
    try:
        payload = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise OperationalPathError(f"operational path manifest is unavailable or invalid: {manifest}") from exc
    if payload.get("schema_version") != _SCHEMA_VERSION:
        raise OperationalPathError(
            f"unsupported operational path schema: {payload.get('schema_version')!r}; expected {_SCHEMA_VERSION!r}"
        )

    paths = payload.get("paths")
    container_paths = payload.get("container_paths")

    def configured(env_name: str, key: str, *, resolve_symlinks: bool = True) -> Path:
        value = env.get(env_name) or _required_string(paths, key, "paths")
        return _host_path(value, root, resolve_symlinks=resolve_symlinks)

    legacy_study_sources: dict[str, tuple[str, Path]] = {}
    for study_id, (env_name, key) in _LEGACY_STUDY_PATHS.items():
        value = env.get(env_name) or _required_string(paths, key, "paths")
        legacy_study_sources[study_id] = (value, _host_path(value, root))

    container_obsidian = env.get("VIXANA_CONTAINER_OBSIDIAN_DIR") or _required_string(
        container_paths, "obsidian_vault", "container_paths"
    )
    container_path = PurePosixPath(container_obsidian)  # a path inside a Linux container, on any host
    if not container_path.is_absolute() or ".." in container_path.parts:
        raise OperationalPathError("container Obsidian path must be absolute and cannot contain '..'")

    return OperationalPaths(
        repo_root=root,
        manifest_path=manifest.resolve(),
        output_root=configured("VIXANA_OUTPUT_ROOT", "output_root"),
        obsidian_vault=configured("VIXANA_OBSIDIAN_VAULT_DIR", "obsidian_vault"),
        browser_worker_python=configured(
            "VIXANA_BROWSER_WORKER_PYTHON", "browser_worker_python", resolve_symlinks=False
        ),
        container_obsidian_vault=container_obsidian,
        _legacy_study_sources=MappingProxyType(legacy_study_sources),
    )
