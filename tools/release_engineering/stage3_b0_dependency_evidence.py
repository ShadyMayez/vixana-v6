"""Offline verification and binding of Stage 3 B0 comparator wheel closures.

Reads wheels, archived PyPI JSON, and uv pylocks as data. It never imports,
installs, builds, or executes a comparator distribution. A closed *Python
distribution* graph is still runtime-unverified and scientifically unapproved.
"""

from __future__ import annotations

from dataclasses import dataclass
import email
import hashlib
import json
from pathlib import Path
import tomllib
from typing import Mapping, Sequence
from urllib.parse import urlparse
import zipfile

from packaging.markers import default_environment
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.tags import compatible_tags, cpython_tags, parse_tag
from packaging.utils import canonicalize_name, parse_wheel_filename

from backend.automl.v6.canonical import canonical_bytes, canonical_digest
from tools.release_engineering.stage3_benchmark_readiness import BenchmarkContractError, DryRunComparisonSlot
from tools.release_engineering.stage3_benchmark_protocol import BenchmarkProtocolDraft
from tools.release_engineering.stage3_benchmark_objectives import BenchmarkObjectiveBinding
from tools.release_engineering.stage3_b0_comparator_configs import (
    BenchmarkComparatorConfiguration, MANIFEST_SHA256, candidate_manifest_sha256,
    proposed_candidate_manifest, verify_configured_receipt_reference,
)

ENVIRONMENT_SCHEMA = "vixana.stage3.b0-dependency-environment/1"
BINDING_SCHEMA = "vixana.stage3.b0-dependency-environment-binding/1"
TARGET_PYTHON = "3.11.15"
TARGET_PLATFORM = "manylinux_2_28_x86_64"
RESOLVER = {"name": "uv", "version": "0.11.15", "binary_only": True}
NATIVE_INVENTORY_SHA256 = "d4f5bca96dd1739b5d556cbd39048e34aba5ac6321ea215f65754ad3c869ed1f"
_ENVIRONMENT_DIRS = {
    "VIXANA_CORE": "core", "TUNED_RF": "tuned_rf",
    "AUTOGLUON": "autogluon", "FLAML": "flaml",
}
ROOT_REQUIREMENTS = {
    "VIXANA_CORE": ("numpy==2.3.5", "scikit-learn==1.8.0", "catboost==1.2.10"),
    "TUNED_RF": ("scikit-learn==1.8.0", "pandas", "psutil>=5.4", "pyarrow>=4.0"),
    "AUTOGLUON": ("autogluon.tabular[skex]==1.6.3", "matplotlib", "pandas",
                  "psutil>=5.4", "pyarrow>=4.0"),
    "FLAML": ("flaml[automl]==2.7.0", "pandas", "psutil>=5.4", "pyarrow>=4.0"),
}
ENVIRONMENT_SCOPE = {
    "VIXANA_CORE": "Core modeling libraries; full VIXANA application and B0 adapter are not closed",
    "TUNED_RF": "AMLB TunedRandomForest adapter libraries; full AMLB runner is not closed",
    "AUTOGLUON": "AMLB AutoGluon adapter libraries with tabular[skex]; full AMLB runner and AutoGluon metapackage are not closed",
    "FLAML": "AMLB FLAML adapter libraries with automl extra; full AMLB runner is not closed",
}
# Canonical payload digests, pinned after wheel-byte and graph verification.
# Raw JSON file hashes are recorded separately in the decision package.
ENVIRONMENT_DIGESTS = {
    "VIXANA_CORE": "e2fe6330e9f41872e29af2edd0880d98f4d850e5f0ec48627119765ccc298cc7",
    "TUNED_RF": "a0dcd9b0220c0c7f003aed176ea457eac7aa8da2347f975aa7bf67bc32e93750",
    "AUTOGLUON": "e3f67eb9afa3dfec86c91fc3cd059d753f501467666521c368a52ab8ecf6b129",
    "FLAML": "c8e80d113c230eeb3cb31843416554704daeb66dbba2a65419746e76026048de",
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _target_tags() -> dict[object, int]:
    platforms = [f"manylinux_2_{n}_x86_64" for n in range(28, 4, -1)]
    platforms += ["manylinux2014_x86_64", "manylinux2010_x86_64", "manylinux1_x86_64"]
    ordered = list(cpython_tags((3, 11), abis=["cp311"], platforms=platforms))
    ordered += list(compatible_tags((3, 11), interpreter="cp311", platforms=platforms))
    return {tag: index for index, tag in enumerate(ordered)}


def _preferred_wheel(wheels: Sequence[Mapping[str, object]]) -> Mapping[str, object]:
    ranks = _target_tags()
    compatible = []
    for wheel in wheels:
        filename = Path(urlparse(str(wheel["url"])).path).name
        try:
            _, _, _, tags = parse_wheel_filename(filename)
        except ValueError as exc:
            raise BenchmarkContractError(f"invalid wheel filename: {filename}") from exc
        matches = tags & ranks.keys()
        if matches:
            compatible.append((min(ranks[tag] for tag in matches), filename, wheel))
    if not compatible:
        raise BenchmarkContractError("no target-compatible binary wheel")
    return min(compatible)[2]


def _target_marker_environment() -> dict[str, str]:
    environment = default_environment()
    environment.update({
        "python_version": "3.11", "python_full_version": TARGET_PYTHON,
        "implementation_version": TARGET_PYTHON,
        "implementation_name": "cpython", "platform_python_implementation": "CPython",
        "sys_platform": "linux", "os_name": "posix",
        "platform_machine": "x86_64", "platform_system": "Linux",
    })
    return environment


def _wheel_metadata(path: Path, expected_name: str, expected_version: str) -> tuple[bytes, list[str], str | None]:
    filename_name, filename_version, _, filename_tags = parse_wheel_filename(path.name)
    if canonicalize_name(filename_name) != expected_name or str(filename_version) != expected_version:
        raise BenchmarkContractError("wheel filename package identity mismatch")
    try:
        with zipfile.ZipFile(path) as archive:
            metadata_names = [name for name in archive.namelist() if name.endswith(".dist-info/METADATA")]
            wheel_names = [name for name in archive.namelist() if name.endswith(".dist-info/WHEEL")]
            if len(metadata_names) != 1 or len(wheel_names) != 1:
                raise BenchmarkContractError("wheel METADATA or WHEEL record missing/ambiguous")
            metadata = archive.read(metadata_names[0])
            wheel_record = email.message_from_bytes(archive.read(wheel_names[0]))
    except (OSError, zipfile.BadZipFile, KeyError) as exc:
        raise BenchmarkContractError("distribution is not a readable wheel") from exc
    message = email.message_from_bytes(metadata)
    if (canonicalize_name(message.get("Name", "")) != expected_name
            or message.get("Version") != expected_version):
        raise BenchmarkContractError("wheel METADATA package identity mismatch")
    declared = set()
    for value in wheel_record.get_all("Tag") or []:
        declared.update(parse_tag(value))
    if not filename_tags or not filename_tags.issubset(declared):
        raise BenchmarkContractError("wheel filename tags differ from WHEEL metadata")
    return metadata, message.get_all("Requires-Dist") or [], message.get("Requires-Python")


def _dependency_graph(
    root_requirements: Sequence[str], wheel_metadata: Mapping[str, tuple[str, Sequence[str], str | None]],
) -> tuple[list[dict[str, str]], dict[str, list[str]]]:
    packages = set(wheel_metadata)
    roots = [Requirement(value) for value in root_requirements]
    extras = {canonicalize_name(item.name): set(item.extras) for item in roots}
    for item in roots:
        key = canonicalize_name(item.name)
        if key not in packages or not item.specifier.contains(wheel_metadata[key][0]):
            raise BenchmarkContractError(f"root requirement missing or incompatible: {item}")
    marker_environment = _target_marker_environment()
    edges: set[tuple[str, str, str]] = set()
    reachable = set(extras)
    while True:
        prior = (set(reachable), {key: set(value) for key, value in extras.items()})
        edges.clear()
        for key in sorted(reachable):
            version, requirements, requires_python = wheel_metadata[key]
            if requires_python and not SpecifierSet(requires_python).contains(TARGET_PYTHON):
                raise BenchmarkContractError(f"unsupported target Python for {key}=={version}")
            for raw in requirements:
                requirement = Requirement(raw)
                active = any(
                    requirement.marker is None or requirement.marker.evaluate({**marker_environment, "extra": extra})
                    for extra in {"", *extras.get(key, set())}
                )
                if not active:
                    continue
                target = canonicalize_name(requirement.name)
                if target not in packages:
                    raise BenchmarkContractError(f"missing transitive dependency: {key} requires {requirement}")
                if requirement.url or not requirement.specifier.contains(wheel_metadata[target][0]):
                    raise BenchmarkContractError(f"conflicting transitive dependency: {key} requires {requirement}")
                edges.add((key, str(requirement), target))
                reachable.add(target)
                extras.setdefault(target, set()).update(requirement.extras)
        if prior == (reachable, extras):
            break
    if reachable != packages:
        raise BenchmarkContractError(f"orphan or unaccounted packages: {sorted(packages - reachable)}")
    return ([{"from": source, "requirement": requirement, "to": target}
             for source, requirement, target in sorted(edges)],
            {key: sorted(value) for key, value in sorted(extras.items())})


def build_verified_environment_payload(
    comparator: str, *, input_path: Path, pylock_path: Path,
    wheel_dir: Path, metadata_dir: Path,
) -> dict[str, object]:
    """Recompute a candidate closure solely from archived metadata and wheel bytes."""
    if comparator not in ROOT_REQUIREMENTS:
        raise BenchmarkContractError("comparator has no binary closure policy")
    candidate_manifest_sha256()
    entry = next(item for item in proposed_candidate_manifest()["comparators"]
                 if item["comparator"] == comparator)
    input_bytes = input_path.read_bytes()
    expected_input = ("\n".join(ROOT_REQUIREMENTS[comparator]) + "\n").encode()
    if input_bytes != expected_input:
        raise BenchmarkContractError("resolution roots differ from B0 candidate policy")
    lock_bytes = pylock_path.read_bytes()
    try:
        lock = tomllib.loads(lock_bytes.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise BenchmarkContractError("resolution pylock is invalid") from exc
    if (lock.get("lock-version") != "1.0"
            or lock.get("created-by") != RESOLVER["name"]
            or lock.get("requires-python") != f">={TARGET_PYTHON}"):
        raise BenchmarkContractError("resolution target or tool identity mismatch")
    lock_packages = lock.get("packages")
    if not isinstance(lock_packages, list) or not lock_packages:
        raise BenchmarkContractError("resolution package graph missing")
    rows: list[dict[str, object]] = []
    metadata_for_graph: dict[str, tuple[str, Sequence[str], str | None]] = {}
    for package in lock_packages:
        name, version = canonicalize_name(package["name"]), package["version"]
        if name in metadata_for_graph:
            raise BenchmarkContractError("duplicate package in resolution")
        wheel = _preferred_wheel(package.get("wheels") or [])
        filename = Path(urlparse(wheel["url"]).path).name
        published_hash = wheel["hashes"]["sha256"]
        published_size = wheel["size"]
        path = wheel_dir / filename
        if not path.is_file() or path.stat().st_size != published_size or _sha256(path) != published_hash:
            raise BenchmarkContractError(f"wheel bytes missing or changed: {name}=={version}")
        pypi_url = f"https://pypi.org/pypi/{name}/{version}/json"
        pypi_path = metadata_dir / f"{name}-{version}.json"
        try:
            pypi_bytes = pypi_path.read_bytes()
            published = json.loads(pypi_bytes)
        except (OSError, ValueError) as exc:
            raise BenchmarkContractError(f"PyPI provenance missing: {name}=={version}") from exc
        matches = [item for item in published.get("urls", []) if item.get("filename") == filename]
        if (len(matches) != 1 or matches[0].get("digests", {}).get("sha256") != published_hash
                or matches[0].get("size") != published_size or matches[0].get("url") != wheel["url"]):
            raise BenchmarkContractError(f"published distribution identity mismatch: {filename}")
        metadata_bytes, requirements, requires_python = _wheel_metadata(path, name, version)
        if requires_python and not SpecifierSet(requires_python).contains(TARGET_PYTHON):
            raise BenchmarkContractError(f"unsupported target Python for {name}=={version}")
        metadata_for_graph[name] = (version, requirements, requires_python)
        rows.append({
            "name": name, "version": version, "filename": filename,
            "download_url": wheel["url"], "size": published_size,
            "published_sha256": published_hash, "verified_sha256": published_hash,
            "wheel_metadata_sha256": hashlib.sha256(metadata_bytes).hexdigest(),
            "pypi_json_url": pypi_url,
            "pypi_json_sha256": hashlib.sha256(pypi_bytes).hexdigest(),
            "requires_python": requires_python,
        })
    edges, extras = _dependency_graph(ROOT_REQUIREMENTS[comparator], metadata_for_graph)
    rows.sort(key=lambda item: item["name"])
    expected_top_levels = {
        canonicalize_name(artifact["package"]): artifact["version"]
        for artifact in entry["published_top_level_artifacts"]
    }
    for name, version in expected_top_levels.items():
        if name not in metadata_for_graph or metadata_for_graph[name][0] != version:
            raise BenchmarkContractError(f"candidate framework identity mismatch: {name}")
    inventory_path = (Path(__file__).resolve().parents[2]
                      / "docs/benchmark/stage3_b0_native_inventory.json")
    inventory_bytes = inventory_path.read_bytes()
    if hashlib.sha256(inventory_bytes).hexdigest() != NATIVE_INVENTORY_SHA256:
        raise BenchmarkContractError("static native dependency inventory changed")
    inventory = json.loads(inventory_bytes)[_ENVIRONMENT_DIRS[comparator]]
    if inventory["readelf_errors"] or not inventory["dynamic_loading_not_verified"]:
        raise BenchmarkContractError("static native dependency inventory is incomplete")
    return {
        "schema": ENVIRONMENT_SCHEMA,
        "comparator": comparator,
        "candidate_manifest_sha256": MANIFEST_SHA256,
        "framework_version_proposed": entry["framework_version_proposed"],
        "adapter_source_revision": entry["adapter_source_revision"],
        "adapter_source_path": entry["adapter_source_path"],
        "adapter_source_sha256": entry["adapter_source_sha256"],
        "vixana_source_snapshot": entry["vixana_source_snapshot"],
        "candidate_configuration_digest": canonical_digest(entry["candidate_configuration"]),
        "task_objective_digests": {str(task["task_id"]): canonical_digest(task)
                                   for task in entry["task_objectives"]},
        "target": {"implementation": "CPython", "python": TARGET_PYTHON,
                   "platform": TARGET_PLATFORM, "architecture": "x86_64"},
        "root_requirements": list(ROOT_REQUIREMENTS[comparator]),
        "environment_scope": ENVIRONMENT_SCOPE[comparator],
        "resolution": {
            **RESOLVER, "input_sha256": hashlib.sha256(input_bytes).hexdigest(),
            "pylock_sha256": hashlib.sha256(lock_bytes).hexdigest(),
            "source_index": "https://pypi.org/simple/",
        },
        "packages": rows, "dependency_edges": edges, "active_extras": extras,
        "native_static_inventory": {
            "raw_sha256": NATIVE_INVENTORY_SHA256,
            "member_count": inventory["native_member_count"],
            "external_or_system_sonames": inventory["external_or_system_sonames"],
            "method": inventory["scanner"],
        },
        "python_distribution_status": "DEPENDENCY_CLOSED_CANDIDATE",
        "artifact_bytes_status": "VERIFIED_FROM_ARCHIVED_PYPI_AND_LOCAL_BYTES",
        "native_runtime_status": "NOT_VERIFIED",
        "framework_runtime_status": "NOT_VERIFIED",
        "benchmark_executable_status": "NOT_VERIFIED",
        "scientific_eligibility_status": "INDEPENDENT_SCIENCE_REVIEW_PENDING",
        "physical_fit_authority": 0,
    }


@dataclass(frozen=True, init=False)
class VerifiedDependencyEnvironment:
    _canonical: bytes
    digest: str
    comparator: str

    def __init__(self, payload: Mapping[str, object], *, input_path: Path,
                 pylock_path: Path, wheel_dir: Path, metadata_dir: Path):
        if not isinstance(payload, Mapping):
            raise BenchmarkContractError("dependency environment must be a mapping")
        try:
            raw = canonical_bytes(payload)
            record = json.loads(raw)
        except (TypeError, ValueError) as exc:
            raise BenchmarkContractError("dependency environment is not canonical") from exc
        comparator = record.get("comparator")
        if comparator not in ENVIRONMENT_DIGESTS:
            raise BenchmarkContractError("dependency environment manifest is not pinned")
        if canonical_digest(record) != ENVIRONMENT_DIGESTS[comparator]:
            raise BenchmarkContractError("dependency environment canonical digest changed")
        expected = build_verified_environment_payload(
            comparator, input_path=input_path, pylock_path=pylock_path,
            wheel_dir=wheel_dir, metadata_dir=metadata_dir,
        )
        if raw != canonical_bytes(expected):
            raise BenchmarkContractError("dependency environment differs from verified bytes")
        object.__setattr__(self, "_canonical", raw)
        object.__setattr__(self, "digest", canonical_digest(record))
        object.__setattr__(self, "comparator", comparator)

    def primitive(self) -> dict[str, object]:
        return json.loads(self._canonical)


@dataclass(frozen=True, init=False)
class DependencyEnvironmentBinding:
    _canonical: bytes
    digest: str

    def __init__(self, environment: VerifiedDependencyEnvironment,
                 configuration: BenchmarkComparatorConfiguration,
                 objective: BenchmarkObjectiveBinding, protocol: BenchmarkProtocolDraft,
                 slot: DryRunComparisonSlot):
        if not isinstance(environment, VerifiedDependencyEnvironment):
            raise BenchmarkContractError("locally reverified dependency environment required")
        BenchmarkComparatorConfiguration(configuration.primitive(), objective, protocol, slot)
        if environment.comparator != slot.comparator:
            raise BenchmarkContractError("dependency environment comparator differs from slot")
        entry = next(item for item in proposed_candidate_manifest()["comparators"]
                     if item["comparator"] == slot.comparator)
        record = environment.primitive()
        task = next(item for item in entry["task_objectives"]
                    if item["task_id"] == slot.task.task_id)
        if (record["candidate_manifest_sha256"] != MANIFEST_SHA256
                or record["adapter_source_sha256"] != entry["adapter_source_sha256"]
                or record["candidate_configuration_digest"] != canonical_digest(entry["candidate_configuration"])
                or record["task_objective_digests"][str(slot.task.task_id)] != canonical_digest(task)):
            raise BenchmarkContractError("dependency environment source or objective mismatch")
        payload = {
            "schema": BINDING_SCHEMA, "comparator": slot.comparator,
            "environment_digest": environment.digest, "configuration_digest": configuration.digest,
            "objective_binding_digest": objective.digest, "protocol_digest": protocol.digest,
            "slot_digest": slot.digest, "dependency_status": "DEPENDENCY_CLOSED_CANDIDATE",
            "runtime_status": "NOT_VERIFIED", "scientific_status": "INDEPENDENT_SCIENCE_REVIEW_PENDING",
        }
        raw = canonical_bytes(payload)
        object.__setattr__(self, "_canonical", raw)
        object.__setattr__(self, "digest", canonical_digest(payload))

    def primitive(self) -> dict[str, object]:
        return json.loads(self._canonical)


def verify_environment_receipt_reference(
    environment_binding: DependencyEnvironmentBinding,
    environment: VerifiedDependencyEnvironment,
    configuration: BenchmarkComparatorConfiguration,
    objective: BenchmarkObjectiveBinding, protocol: BenchmarkProtocolDraft,
    slot: DryRunComparisonSlot, receipt_payload: Mapping[str, object],
):
    """Preserve existing v1/v2 reference checks without granting a result claim."""
    if not isinstance(environment_binding, DependencyEnvironmentBinding):
        raise BenchmarkContractError("validated dependency binding required")
    expected = DependencyEnvironmentBinding(environment, configuration, objective, protocol, slot)
    if environment_binding.digest != expected.digest:
        raise BenchmarkContractError("dependency binding differs from slot")
    return verify_configured_receipt_reference(configuration, objective, protocol, slot, receipt_payload)
