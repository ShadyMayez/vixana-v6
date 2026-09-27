"""Versioned census V3: bound root registry and proven root-set completeness.

Enforces:
REGISTERED_FIT_CAPABLE_ROOT_SET == CLOSED_ROOT_SET
CLOSED_ROOT_SET == SNAPSHOT_BACKED_ROOT_SET ∪ VERIFIED_ZERO_FIT_ROOT_SET
(with snapshot and zero-fit sets disjoint).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .canonical import canonical_digest
from .external_execution_root_snapshot import (
    SNAPSHOT_SCHEMA_V1,
    verify_external_execution_root_snapshot,
)
from .final_runtime_qualification_v2 import (
    CENSUS_FIELDS,
    COUNT_KEYS,
    _safe_relative,
    build_physical_fit_census_v1,
    parse_physical_fit_census_v1,
)
from .final_scientific_specification import (
    REF,
    _exact_tree,
    _ref,
    read_scientific_reference,
)
from .physical_fit_execution_root_registry import (
    REGISTRY_PROJECTION_SCHEMA_V1,
    ZERO_FIT_PROOF_SCHEMA,
    verify_execution_root_registry,
)

CENSUS_SCHEMA_V3 = "vixana.v6.physical-fit-census/3.0"

REPOSITORY_EXECUTION_ROOT = "REPOSITORY_EXECUTION_ROOT"
SEALED_EXTERNAL_EXECUTION_ROOT_SNAPSHOT = "SEALED_EXTERNAL_EXECUTION_ROOT_SNAPSHOT"
VERIFIED_ZERO_FIT_ROOT = "VERIFIED_ZERO_FIT_ROOT"

SOURCE_FIELDS = {
    "kind": str,
    "repository_root": str,
    "root_id": str,
    "snapshot": dict,
    "zero_fit_proof": dict,
    "source_census_digest": str,
}


def _source_census(repo: Path, source: dict[str, Any]) -> dict[str, Any]:
    kind = source["kind"]
    if kind == REPOSITORY_EXECUTION_ROOT:
        if source["snapshot"] != {} or source["zero_fit_proof"] != {}:
            raise ValueError("repository source cannot carry snapshot or zero-fit proof")
        _safe_relative(source["repository_root"])
        census = build_physical_fit_census_v1(repo, (source["repository_root"],))
    elif kind == SEALED_EXTERNAL_EXECUTION_ROOT_SNAPSHOT:
        if source["repository_root"] != "" or source["zero_fit_proof"] != {}:
            raise ValueError("snapshot source cannot carry repository root or zero-fit proof")
        _ref(source["snapshot"], SNAPSHOT_SCHEMA_V1, "execution snapshot")
        census = verify_external_execution_root_snapshot(repo, source["snapshot"])["live_census"]
    elif kind == VERIFIED_ZERO_FIT_ROOT:
        if source["repository_root"] != "" or source["snapshot"] != {}:
            raise ValueError("zero-fit source cannot carry repository root or snapshot")
        _ref(source["zero_fit_proof"], ZERO_FIT_PROOF_SCHEMA, "zero-fit proof")
        proof = read_scientific_reference(repo, source["zero_fit_proof"])
        if (proof["physical_started_count"] != 0 or proof["physical_finished_count"] != 0
                or proof["gate6_attempt_receipts_count"] != 0 or proof["test_only_records_count"] != 0
                or proof["model_artifacts_count"] != 0 or proof["prediction_artifacts_count"] != 0):
            raise ValueError("zero-fit proof contains real fit counts")
        census = {
            "schema_version": "vixana.v6.physical-fit-census/1.0",
            "execution_roots": [source["root_id"]],
            "total_real_physical_fits": 0,
            "gate6_managed_fits": 0,
            "test_only_direct_fits": 0,
            "completed": 0,
            "failed": 0,
            "fault_injected_terminal": 0,
            "unresolved": 0,
            "duplicates": 0,
            "unprovenanced": 0,
            "unknown_artifacts": 0,
            "by_purpose": {},
            "fits": [],
        }
    else:
        raise ValueError(f"unknown execution source kind: {kind}")
    if canonical_digest(census) != source["source_census_digest"]:
        raise ValueError("source census identity mismatch")
    return census


def parse_physical_fit_census_v3(value: object) -> dict[str, Any]:
    fields = {key: spec for key, spec in CENSUS_FIELDS.items() if key != "execution_roots"}
    fields["execution_sources"] = [SOURCE_FIELDS]
    fields["root_registry"] = REF
    _exact_tree(value, fields, "physical-fit census V3")
    c = value
    if c["schema_version"] != CENSUS_SCHEMA_V3 or not c["execution_sources"]:
        raise ValueError("census V3 schema/sources invalid")
    _ref(c["root_registry"], REGISTRY_PROJECTION_SCHEMA_V1, "root registry reference")

    if len({canonical_digest(source) for source in c["execution_sources"]}) != len(c["execution_sources"]):
        raise ValueError("duplicate execution source")

    for source in c["execution_sources"]:
        kind = source["kind"]
        if kind not in {REPOSITORY_EXECUTION_ROOT, SEALED_EXTERNAL_EXECUTION_ROOT_SNAPSHOT, VERIFIED_ZERO_FIT_ROOT}:
            raise ValueError(f"unknown execution source kind: {kind}")
        if kind == REPOSITORY_EXECUTION_ROOT:
            _safe_relative(source["repository_root"])
            if source["snapshot"] != {} or source["zero_fit_proof"] != {}:
                raise ValueError("repository source cannot carry snapshot or zero-fit proof")
        elif kind == SEALED_EXTERNAL_EXECUTION_ROOT_SNAPSHOT:
            if source["repository_root"] != "" or source["zero_fit_proof"] != {}:
                raise ValueError("snapshot source cannot carry repository root or zero-fit proof")
            _ref(source["snapshot"], SNAPSHOT_SCHEMA_V1, "execution snapshot")
        else:
            if source["repository_root"] != "" or source["snapshot"] != {}:
                raise ValueError("zero-fit source cannot carry repository root or snapshot")
            _ref(source["zero_fit_proof"], ZERO_FIT_PROOF_SCHEMA, "zero-fit proof")

        digest = source["source_census_digest"]
        if (type(digest) is not str or len(digest) != 64
                or any(char not in "0123456789abcdef" for char in digest)):
            raise ValueError("source census digest invalid")

    proxy = {**c, "schema_version": "vixana.v6.physical-fit-census/1.0",
             "execution_roots": ["census_v3_validation"]}
    del proxy["execution_sources"]
    del proxy["root_registry"]
    parse_physical_fit_census_v1(proxy)
    return c


def build_physical_fit_census_v3(repo_root: Path, sources: list[dict[str, Any]],
                                 registry_ref: dict[str, str]) -> dict[str, Any]:
    repo = Path(repo_root).resolve(strict=True)
    if not sources:
        raise ValueError("execution sources required")
    _ref(registry_ref, REGISTRY_PROJECTION_SCHEMA_V1, "root registry")
    registry = read_scientific_reference(repo, registry_ref)
    verify_execution_root_registry(registry, repo)

    # Prove root-set completeness against the registry
    reg_set = set(registry["registered_root_ids"])
    closed_set = set(registry["closed_root_ids"])
    snap_set = set(registry["snapshot_backed_root_ids"])
    zero_set = set(registry["verified_zero_fit_root_ids"])

    if reg_set != closed_set:
        raise ValueError(f"registry has unclosed roots: {reg_set - closed_set}")
    if closed_set != (snap_set | zero_set) or not snap_set.isdisjoint(zero_set):
        raise ValueError("registry closed set is not disjoint union of snapshot and zero-fit roots")

    source_snap_ids = {s["root_id"] for s in sources if s["kind"] == SEALED_EXTERNAL_EXECUTION_ROOT_SNAPSHOT}
    source_zero_ids = {s["root_id"] for s in sources if s["kind"] == VERIFIED_ZERO_FIT_ROOT}

    if source_snap_ids != snap_set:
        raise ValueError(f"census sources snapshot mismatch: expected {snap_set}, got {source_snap_ids}")
    if source_zero_ids != zero_set:
        raise ValueError(f"census sources zero-fit mismatch: expected {zero_set}, got {source_zero_ids}")

    parts = [_source_census(repo, source) for source in sources]
    fits = sorted((row for part in parts for row in part["fits"]), key=lambda row: row["fit_identity"])
    purposes: dict[str, int] = {}
    for part in parts:
        for purpose, count in part["by_purpose"].items():
            purposes[purpose] = purposes.get(purpose, 0) + count
    counts = {key: sum(part[key] for part in parts) for key in COUNT_KEYS}

    return parse_physical_fit_census_v3({
        "schema_version": CENSUS_SCHEMA_V3,
        "root_registry": registry_ref,
        "execution_sources": sources,
        "fits": fits,
        "by_purpose": purposes,
        **counts,
    })


def verify_physical_fit_census_v3(value: object, repo_root: Path) -> None:
    c = parse_physical_fit_census_v3(value)
    repo = Path(repo_root).resolve(strict=True)
    reproduced = build_physical_fit_census_v3(repo, c["execution_sources"], c["root_registry"])
    if c != reproduced:
        raise ValueError("census V3 reproduction mismatch")


def repository_execution_source(repo_root: Path, relative_root: str) -> dict[str, Any]:
    _safe_relative(relative_root)
    census = build_physical_fit_census_v1(repo_root, (relative_root,))
    return {
        "kind": REPOSITORY_EXECUTION_ROOT,
        "repository_root": relative_root,
        "root_id": "REPOSITORY",
        "snapshot": {},
        "zero_fit_proof": {},
        "source_census_digest": canonical_digest(census),
    }


def sealed_external_execution_source(repo_root: Path, snapshot_ref: dict[str, str],
                                     root_id: str) -> dict[str, Any]:
    _ref(snapshot_ref, SNAPSHOT_SCHEMA_V1, "execution snapshot")
    snapshot = verify_external_execution_root_snapshot(repo_root, snapshot_ref)
    return {
        "kind": SEALED_EXTERNAL_EXECUTION_ROOT_SNAPSHOT,
        "repository_root": "",
        "root_id": root_id,
        "snapshot": snapshot_ref,
        "zero_fit_proof": {},
        "source_census_digest": canonical_digest(snapshot["live_census"]),
    }


def verified_zero_fit_execution_source(repo_root: Path, proof_ref: dict[str, str],
                                       root_id: str) -> dict[str, Any]:
    _ref(proof_ref, ZERO_FIT_PROOF_SCHEMA, "zero-fit proof")
    dummy_census = {
        "schema_version": "vixana.v6.physical-fit-census/1.0",
        "execution_roots": [root_id],
        "total_real_physical_fits": 0,
        "gate6_managed_fits": 0,
        "test_only_direct_fits": 0,
        "completed": 0,
        "failed": 0,
        "fault_injected_terminal": 0,
        "unresolved": 0,
        "duplicates": 0,
        "unprovenanced": 0,
        "unknown_artifacts": 0,
        "by_purpose": {},
        "fits": [],
    }
    return {
        "kind": VERIFIED_ZERO_FIT_ROOT,
        "repository_root": "",
        "root_id": root_id,
        "snapshot": {},
        "zero_fit_proof": proof_ref,
        "source_census_digest": canonical_digest(dummy_census),
    }
