"""Offline, no-fit verification of the four isolated AMLB B0 runner candidates.

Resolver output is input evidence, not a trust anchor. This module checks local
bytes, published PyPI identities, source-build provenance, wheel RECORDs, active
requirements, and the existing B0 comparator/slot contracts. It imports no
comparator distribution and grants no runtime or scientific authority.
"""
from __future__ import annotations

import base64
import csv
from dataclasses import dataclass
import hashlib
import io
import json
from pathlib import Path
import tomllib
from urllib.parse import urlparse
import zipfile

from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name

from backend.automl.v6.canonical import canonical_bytes, canonical_digest
from tools.release_engineering.stage3_b0_dependency_evidence import (
    TARGET_PYTHON, TARGET_PLATFORM, _dependency_graph, _preferred_wheel,
    _sha256, _wheel_metadata,
)
from tools.release_engineering.stage3_b0_comparator_configs import (
    MANIFEST_SHA256, BenchmarkComparatorConfiguration, proposed_candidate_manifest,
)
from tools.release_engineering.stage3_benchmark_objectives import BenchmarkObjectiveBinding
from tools.release_engineering.stage3_benchmark_protocol import BenchmarkProtocolDraft
from tools.release_engineering.stage3_benchmark_readiness import BenchmarkContractError, DryRunComparisonSlot

SCHEMA = "vixana.stage3.b0-amlb-runner-closure/1"
BUILD_SCHEMA = "vixana.stage3.b0-source-build/1"
SOURCE_COMMIT = "73823c55d8674761aab25520a75cbeea065ca124"
CANDIDATES = ("VIXANA_CORE", "TUNED_RF", "FLAML", "AUTOGLUON")
DIRECTORIES = {"VIXANA_CORE": "core", "TUNED_RF": "tuned_rf", "FLAML": "flaml", "AUTOGLUON": "autogluon"}
SOURCE_WHEELS = {"openml": "0.13.1", "liac-arff": "2.5.0"}
BUILD_DIGEST = "52cc8b808a3b6c6b908e65069467ad54f73e5d32f6abe5c62866db8e30c23c30"
RUNNER_DIGESTS = {
    "VIXANA_CORE": "51c61559f039c0994649f625556c5aa5607b7187b287f6084cd080c393c6c332",
    "TUNED_RF": "928cb91729be3f6660d83e9157356775c7bc3ad3852253f056590f05d125682c",
    "FLAML": "546ef14f257c05d987ef277e71518d9bd746f0d80f5aec8036c0e5bca4d9b336",
    "AUTOGLUON": "592c624138160a14f36527ab229c14cf58b19c6d2f954a6e165b222b8e7d3606",
}


def _record_integrity(path: Path) -> None:
    """Check ZIP CRC and wheel RECORD hashes, including path containment."""
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)) or any(
            Path(name).is_absolute() or ".." in Path(name).parts for name in names
        ):
            raise BenchmarkContractError("unsafe or duplicate wheel member")
        records = [name for name in names if name.endswith(".dist-info/RECORD") and "/" not in name.removesuffix("/RECORD")]
        if len(records) != 1:
            raise BenchmarkContractError("wheel RECORD missing or ambiguous")
        rows = list(csv.reader(io.StringIO(archive.read(records[0]).decode())))
        seen = set()
        for member, encoded, size in rows:
            if member in seen or member not in names:
                raise BenchmarkContractError("wheel RECORD member mismatch")
            seen.add(member)
            data = archive.read(member)
            if size and len(data) != int(size):
                raise BenchmarkContractError("wheel RECORD size mismatch")
            if encoded:
                algorithm, value = encoded.split("=", 1)
                if algorithm != "sha256" or base64.urlsafe_b64decode(value + "=") != hashlib.sha256(data).digest():
                    raise BenchmarkContractError("wheel RECORD hash mismatch")
        if seen != {name for name in names if not name.endswith("/")}:
            raise BenchmarkContractError("wheel RECORD incomplete")


def verify_source_build(build: dict, *, artifact_dir: Path) -> None:
    if build.get("schema") != BUILD_SCHEMA or build.get("source_date_epoch") != 1700000000 or canonical_digest(build) != BUILD_DIGEST:
        raise BenchmarkContractError("source-build provenance missing or changed")
    if build.get("independent_build_runs") != [5, 6] or build.get("stamped_builds_byte_identical") is not True or build.get("runtime_status") != "NOT_VERIFIED" or build.get("physical_fit_authority") != 0:
        raise BenchmarkContractError("source-build status or repeat evidence mismatch")
    if build.get("isolation") != "bubblewrap-unprivileged-no-network-disposable-filesystem":
        raise BenchmarkContractError("source-build isolation identity mismatch")
    if build.get("python") != TARGET_PYTHON or build.get("frontend") != "pip 26.1.2" or build.get("backend") != "setuptools 82.0.1 + wheel 0.46.3 + packaging 26.3":
        raise BenchmarkContractError("source-build toolchain mismatch")
    expected = {("openml", "0.13.1"), ("liac-arff", "2.5.0")}
    if {(x.get("name"), x.get("version")) for x in build.get("sources", [])} != expected:
        raise BenchmarkContractError("source package identity mismatch")
    for row in build["sources"]:
        name, version = row["name"], row["version"]
        if row["filename"] != f"{name}-{version}.tar.gz" or not row["url"].startswith("https://files.pythonhosted.org/"):
            raise BenchmarkContractError("source artifact identity mismatch")
        metadata_path = artifact_dir / f"{name}-{version}-refreshed.json"
        source_path = artifact_dir / "sdists" / row["filename"]
        if not metadata_path.is_file() or _sha256(metadata_path) != row["pypi_json_sha256"]:
            raise BenchmarkContractError("source PyPI metadata bytes missing or changed")
        published = json.loads(metadata_path.read_bytes())
        matches = [x for x in published["urls"] if x["filename"] == row["filename"]]
        if len(matches) != 1 or matches[0]["url"] != row["url"] or matches[0]["digests"]["sha256"] != row["sha256"] or matches[0]["size"] != row["size"]:
            raise BenchmarkContractError("source published hash or identity mismatch")
        if not source_path.is_file() or source_path.stat().st_size != row["size"] or _sha256(source_path) != row["sha256"]:
            raise BenchmarkContractError("source archive hash mismatch")
    if {(x.get("name"), x.get("version")) for x in build.get("build_dependencies", [])} != {("setuptools", "82.0.1"), ("wheel", "0.46.3"), ("packaging", "26.3")}:
        raise BenchmarkContractError("build dependency identity mismatch")
    build_graph = {}
    for row in build["build_dependencies"]:
        path = artifact_dir / "build_deps" / row["filename"]
        meta = artifact_dir / "build_deps" / f'{row["name"]}-{row["version"]}.json'
        if not path.is_file() or not meta.is_file() or path.stat().st_size != row["size"] or _sha256(path) != row["sha256"] or _sha256(meta) != row["pypi_json_sha256"]:
            raise BenchmarkContractError("build dependency bytes missing or changed")
        matches = [x for x in json.loads(meta.read_bytes())["urls"] if x["filename"] == row["filename"]]
        if len(matches) != 1 or matches[0]["digests"]["sha256"] != row["sha256"]:
            raise BenchmarkContractError("build dependency publication mismatch")
        _record_integrity(path)
        with zipfile.ZipFile(path) as archive:
            import email
            dist_info = f'{row["name"].replace("-", "_")}-{row["version"]}.dist-info/METADATA'
            message = email.message_from_bytes(archive.read(dist_info))
        if canonicalize_name(message.get("Name", "")) != row["name"] or message.get("Version") != row["version"]:
            raise BenchmarkContractError("build dependency metadata identity mismatch")
        build_graph[row["name"]] = (row["version"], message.get_all("Requires-Dist") or [], message.get("Requires-Python"))
    _dependency_graph([f'{row["name"]}=={row["version"]}' for row in build["build_dependencies"]], build_graph)
    if {(x.get("name"), x.get("version")) for x in build.get("wheels", [])} != expected:
        raise BenchmarkContractError("source-built wheel identity mismatch")
    for row in build["wheels"]:
        for run in (5, 6):
            path = artifact_dir / f"build_run_{run}" / "out" / row["filename"]
            if not path.is_file() or path.stat().st_size != row["size"] or _sha256(path) != row["sha256"]:
                raise BenchmarkContractError("source-built wheel substitution or nonreproducibility")
            _record_integrity(path)
            _wheel_metadata(path, row["name"], row["version"])
        if row["tag"] != "py3-none-any":
            raise BenchmarkContractError("source-built wheel tag mismatch")


def build_runner_payload(comparator: str, *, input_path: Path, pylock_path: Path,
                         wheel_dir: Path, metadata_dir: Path, artifact_dir: Path,
                         build: dict) -> dict:
    if comparator not in CANDIDATES:
        raise BenchmarkContractError("unsupported runner comparator")
    verify_source_build(build, artifact_dir=artifact_dir)
    readiness_path = Path(__file__).resolve().parents[2] / "docs/benchmark/stage3_b0_runner_readiness.json"
    readiness = json.loads(readiness_path.read_bytes())
    if readiness["source_commit"] != SOURCE_COMMIT:
        raise BenchmarkContractError("incorrect AMLB source identity")
    input_bytes = input_path.read_bytes()
    expected_path = readiness_path.parent / "stage3_b0_runner_inputs" / f'{DIRECTORIES[comparator]}_compat_runner.in'
    if input_bytes != expected_path.read_bytes() or b"openml==0.13.1" not in input_bytes or b"liac-arff>=2.5,<3.0" not in input_bytes:
        raise BenchmarkContractError("runner compatibility requirements changed")
    roots = [line.strip() for line in input_bytes.decode().splitlines() if line.strip() and not line.startswith("#")]
    lock_bytes = pylock_path.read_bytes()
    lock = tomllib.loads(lock_bytes.decode())
    if lock.get("lock-version") != "1.0" or lock.get("created-by") != "uv" or lock.get("requires-python") != f">={TARGET_PYTHON}":
        raise BenchmarkContractError("runner target or resolver identity mismatch")
    selected = {}
    graph = {}
    package_rows = []
    provenance = {x["name"]: x for x in build["wheels"]}
    for package in lock["packages"]:
        name, version = canonicalize_name(package["name"]), package["version"]
        if name in selected:
            raise BenchmarkContractError("duplicate runner package")
        wheel = _preferred_wheel(package["wheels"])
        filename = Path(urlparse(wheel["url"]).path).name
        if name in SOURCE_WHEELS:
            if version != SOURCE_WHEELS[name] or filename != provenance[name]["filename"]:
                raise BenchmarkContractError("source-built wheel substitution")
            path = artifact_dir / "build_run_5" / "out" / filename
            if wheel["url"] != f"file:///__verified_source_build__/{filename}":
                raise BenchmarkContractError("source-built wheel URL substitution")
            source = "VERIFIED_SOURCE_BUILD"
            digest = provenance[name]["sha256"]
        else:
            if not wheel["url"].startswith("https://files.pythonhosted.org/"):
                raise BenchmarkContractError("untrusted runner wheel source")
            path = wheel_dir / filename
            digest = wheel["hashes"]["sha256"]
            if not path.is_file() or path.stat().st_size != wheel["size"]:
                raise BenchmarkContractError("runner wheel size mismatch")
            published_path = metadata_dir / f"{name}-{version}.json"
            if not published_path.is_file():
                raise BenchmarkContractError("runner PyPI provenance missing")
            matches = [x for x in json.loads(published_path.read_bytes())["urls"] if x["filename"] == filename]
            if len(matches) != 1 or matches[0]["url"] != wheel["url"] or matches[0]["size"] != wheel["size"] or matches[0]["digests"]["sha256"] != digest:
                raise BenchmarkContractError("runner wheel publication mismatch")
            source = "VERIFIED_PYPI_WHEEL"
        if not path.is_file() or _sha256(path) != digest:
            raise BenchmarkContractError("runner wheel bytes missing or changed")
        _record_integrity(path)
        metadata, requirements, requires_python = _wheel_metadata(path, name, version)
        if requires_python and not SpecifierSet(requires_python).contains(TARGET_PYTHON):
            raise BenchmarkContractError("runner Python incompatibility")
        selected[name] = version
        graph[name] = (version, requirements, requires_python)
        package_rows.append({"name": name, "version": version, "filename": filename,
                             "sha256": digest, "size": path.stat().st_size,
                             "metadata_sha256": hashlib.sha256(metadata).hexdigest(), "provenance": source})
    edges, extras = _dependency_graph(roots, graph)
    entry = next(x for x in proposed_candidate_manifest()["comparators"] if x["comparator"] == comparator)
    for framework in entry["published_top_level_artifacts"]:
        if selected.get(canonicalize_name(framework["package"])) != framework["version"]:
            raise BenchmarkContractError("runner framework identity mismatch")
    compatibility_patch = readiness_path.parent / "stage3_b0_amlb_compat.patch"
    if not compatibility_patch.is_file():
        raise BenchmarkContractError("AMLB compatibility patch missing")
    native_path = readiness_path.parent / "stage3_b0_native_inventory.json"
    native = json.loads(native_path.read_bytes())[DIRECTORIES[comparator]]
    return {"schema": SCHEMA, "comparator": comparator, "amlb_source_commit": SOURCE_COMMIT,
            "runner_readiness_sha256": hashlib.sha256(readiness_path.read_bytes()).hexdigest(),
            "compatibility_patch_sha256": hashlib.sha256(compatibility_patch.read_bytes()).hexdigest(),
            "compatibility_patch_status": "PROPOSED_NOT_APPLIED_RUNTIME_UNVERIFIED",
            "candidate_manifest_sha256": MANIFEST_SHA256,
            "framework_version_proposed": entry["framework_version_proposed"],
            "adapter_source_revision": entry["adapter_source_revision"],
            "adapter_source_sha256": entry["adapter_source_sha256"],
            "candidate_configuration_digest": canonical_digest(entry["candidate_configuration"]),
            "task_objective_digests": {str(x["task_id"]): canonical_digest(x) for x in entry["task_objectives"]},
            "target": {"python": TARGET_PYTHON, "platform": TARGET_PLATFORM},
            "resolution": {"tool": "uv 0.11.15", "binary_only": True,
                           "profile": "AMLB_COMPATIBILITY_PROPOSAL", "input_sha256": hashlib.sha256(input_bytes).hexdigest(),
                           "pylock_sha256": hashlib.sha256(lock_bytes).hexdigest()},
            "source_build_digest": canonical_digest(build),
            "packages": sorted(package_rows, key=lambda x: x["name"]), "dependency_edges": edges,
            "active_extras": extras,
            "native_static_inventory_sha256": hashlib.sha256(native_path.read_bytes()).hexdigest(),
            "native_external_sonames": native["external_or_system_sonames"],
            "python_distribution_status": "DEPENDENCY_CLOSED_CANDIDATE",
            "native_runtime_status": "NOT_VERIFIED", "runner_runtime_status": "NOT_VERIFIED",
            "scientific_eligibility_status": "INDEPENDENT_SCIENCE_REVIEW_PENDING",
            "physical_fit_authority": 0}


@dataclass(frozen=True, init=False)
class VerifiedRunnerClosure:
    _canonical: bytes
    digest: str
    comparator: str

    def __init__(self, payload: dict, *, input_path: Path, pylock_path: Path,
                 wheel_dir: Path, metadata_dir: Path, artifact_dir: Path, build: dict):
        expected = build_runner_payload(payload.get("comparator"), input_path=input_path,
            pylock_path=pylock_path, wheel_dir=wheel_dir, metadata_dir=metadata_dir,
            artifact_dir=artifact_dir, build=build)
        if canonical_digest(payload) != RUNNER_DIGESTS[expected["comparator"]] or canonical_bytes(payload) != canonical_bytes(expected):
            raise BenchmarkContractError("runner closure differs from verified evidence")
        object.__setattr__(self, "_canonical", canonical_bytes(expected))
        object.__setattr__(self, "digest", canonical_digest(expected))
        object.__setattr__(self, "comparator", expected["comparator"])

    def primitive(self) -> dict:
        return json.loads(self._canonical)


def bind_runner_to_slot(runner: VerifiedRunnerClosure, configuration: BenchmarkComparatorConfiguration,
                        objective: BenchmarkObjectiveBinding, protocol: BenchmarkProtocolDraft,
                        slot: DryRunComparisonSlot) -> dict:
    if not isinstance(runner, VerifiedRunnerClosure):
        raise BenchmarkContractError("verified runner closure required")
    BenchmarkComparatorConfiguration(configuration.primitive(), objective, protocol, slot)
    record = runner.primitive()
    if runner.comparator != slot.comparator:
        raise BenchmarkContractError("runner comparator differs from comparison slot")
    entry = next(x for x in proposed_candidate_manifest()["comparators"] if x["comparator"] == slot.comparator)
    task = next(x for x in entry["task_objectives"] if x["task_id"] == slot.task.task_id)
    if record["adapter_source_sha256"] != entry["adapter_source_sha256"] or record["task_objective_digests"].get(str(slot.task.task_id)) != canonical_digest(task):
        raise BenchmarkContractError("runner objective or source differs from comparison slot")
    return {"schema": "vixana.stage3.b0-amlb-runner-slot-binding/1", "runner_digest": runner.digest,
            "comparator": slot.comparator, "configuration_digest": configuration.digest,
            "objective_binding_digest": objective.digest, "protocol_digest": protocol.digest,
            "slot_digest": slot.digest, "runtime_status": "NOT_VERIFIED", "physical_fit_authority": 0}
