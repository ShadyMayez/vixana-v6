"""Offline, byte-backed verification of Core B0 source-import wheel scopes."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import tomllib
from urllib.parse import urlparse

from backend.automl.v6.canonical import canonical_bytes, canonical_digest
from tools.release_engineering.stage3_benchmark_readiness import BenchmarkContractError
from tools.release_engineering.stage3_b0_dependency_evidence import (
    TARGET_PYTHON, _dependency_graph, _preferred_wheel, _sha256, _wheel_metadata,
)

SCHEMA = "vixana.stage3.b0-core-scope-wheel-environment/1"
SCOPE_DIGESTS = {
    "core_no_fit": "1943245a2e28edf15e240bc2a749961d1ff58a4b37c9a5499845e748afa7ddad",
    "core_execution": "280563154b7526d44c8f9750cb10e90baf634395aabfde0396cd9940323113bf",
}
ROOTS = {
    "core_no_fit": ("packaging==26.3", "rfc8785==0.1.4"),
    "core_execution": ("numpy==2.3.5", "scikit-learn==1.8.0", "catboost==1.2.10",
                       "pandas", "pyarrow", "psutil", "rfc8785==0.1.4"),
}


def rebuild_scope(scope: str, *, input_path: Path, lock_path: Path,
                  wheel_dir: Path, metadata_dir: Path) -> dict[str, object]:
    """Recompute one scoped graph without importing, installing, or building wheels."""
    if scope not in ROOTS:
        raise BenchmarkContractError("unknown Core dependency scope")
    inputs = input_path.read_bytes()
    if inputs != ("\n".join(ROOTS[scope]) + "\n").encode():
        raise BenchmarkContractError("Core source-import roots changed")
    lock_bytes = lock_path.read_bytes()
    try:
        lock = tomllib.loads(lock_bytes.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise BenchmarkContractError("Core pylock invalid") from exc
    if (lock.get("lock-version") != "1.0" or lock.get("created-by") != "uv"
            or lock.get("requires-python") != f">={TARGET_PYTHON}"
            or not isinstance(lock.get("packages"), list)):
        raise BenchmarkContractError("Core resolution target mismatch")
    rows = []
    graph_metadata = {}
    for package in lock["packages"]:
        name, version = package["name"], package["version"]
        if name in graph_metadata:
            raise BenchmarkContractError("duplicate Core package")
        wheel = _preferred_wheel(package.get("wheels") or [])
        filename = Path(urlparse(wheel["url"]).path).name
        path = wheel_dir / filename
        published_hash = wheel["hashes"]["sha256"]
        if not path.is_file() or path.stat().st_size != wheel["size"] or _sha256(path) != published_hash:
            raise BenchmarkContractError(f"Core wheel bytes missing or changed: {filename}")
        pypi_path = metadata_dir / f"{name}-{version}.json"
        try:
            pypi_bytes = pypi_path.read_bytes()
            release = json.loads(pypi_bytes)
        except (OSError, ValueError) as exc:
            raise BenchmarkContractError(f"Core PyPI provenance missing: {name}") from exc
        matches = [item for item in release.get("urls", []) if item.get("filename") == filename]
        if (len(matches) != 1 or matches[0].get("digests", {}).get("sha256") != published_hash
                or matches[0].get("size") != wheel["size"] or matches[0].get("url") != wheel["url"]):
            raise BenchmarkContractError(f"Core published artifact mismatch: {filename}")
        metadata, requirements, requires_python = _wheel_metadata(path, name, version)
        graph_metadata[name] = (version, requirements, requires_python)
        rows.append({
            "name": name, "version": version, "filename": filename,
            "download_url": wheel["url"], "size": wheel["size"],
            "published_sha256": published_hash, "verified_sha256": published_hash,
            "wheel_metadata_sha256": hashlib.sha256(metadata).hexdigest(),
            "pypi_json_sha256": hashlib.sha256(pypi_bytes).hexdigest(),
            "requires_python": requires_python,
        })
    edges, extras = _dependency_graph(ROOTS[scope], graph_metadata)
    return {
        "schema": SCHEMA, "scope": scope,
        "core_v1_source_snapshot_commit": "784718003c55485f19d76f15f39e0c264e41fdbb",
        "target": {"implementation": "CPython", "python": TARGET_PYTHON,
                   "platform": "manylinux_2_28_x86_64"},
        "resolver": {"name": "uv", "version": "0.11.15", "binary_only": True,
                     "input_sha256": hashlib.sha256(inputs).hexdigest(),
                     "pylock_sha256": hashlib.sha256(lock_bytes).hexdigest()},
        "roots": list(ROOTS[scope]), "packages": rows,
        "dependency_edges": edges, "active_extras": extras,
        "artifact_bytes_status": "VERIFIED_FROM_PYPI_AND_LOCAL_BYTES",
        "python_distribution_status": "DEPENDENCY_CLOSED_CANDIDATE",
        "runtime_status": "NOT_VERIFIED", "scientific_eligibility_status": "PENDING",
        "physical_fit_authority": 0,
    }


@dataclass(frozen=True, init=False)
class VerifiedCoreScope:
    _canonical: bytes
    digest: str
    scope: str

    def __init__(self, payload: dict[str, object], *, input_path: Path,
                 lock_path: Path, wheel_dir: Path, metadata_dir: Path):
        try:
            raw = canonical_bytes(payload)
            scope = payload["scope"]
        except (TypeError, ValueError, KeyError) as exc:
            raise BenchmarkContractError("Core scope manifest invalid") from exc
        if scope not in SCOPE_DIGESTS or canonical_digest(payload) != SCOPE_DIGESTS[scope]:
            raise BenchmarkContractError("Core scope canonical digest changed")
        expected = rebuild_scope(scope, input_path=input_path, lock_path=lock_path,
                                 wheel_dir=wheel_dir, metadata_dir=metadata_dir)
        if raw != canonical_bytes(expected):
            raise BenchmarkContractError("Core scope differs from locally verified bytes")
        object.__setattr__(self, "_canonical", raw)
        object.__setattr__(self, "digest", SCOPE_DIGESTS[scope])
        object.__setattr__(self, "scope", scope)

    def primitive(self) -> dict[str, object]:
        return json.loads(self._canonical)
