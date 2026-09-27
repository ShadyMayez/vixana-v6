"""Versioned census of repository roots and sealed external execution snapshots."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .canonical import canonical_digest
from .external_execution_root_snapshot import (
    SNAPSHOT_SCHEMA_V1, verify_external_execution_root_snapshot,
)
from .final_runtime_qualification_v2 import (
    CENSUS_FIELDS, COUNT_KEYS, _safe_relative, build_physical_fit_census_v1,
    parse_physical_fit_census_v1,
)
from .final_scientific_specification import _exact_tree, _ref

CENSUS_SCHEMA_V2 = "vixana.v6.physical-fit-census/2.0"
REPOSITORY_EXECUTION_ROOT = "REPOSITORY_EXECUTION_ROOT"
SEALED_EXTERNAL_EXECUTION_ROOT_SNAPSHOT = "SEALED_EXTERNAL_EXECUTION_ROOT_SNAPSHOT"
SOURCE_FIELDS = {"kind": str, "repository_root": str, "snapshot": dict,
                 "source_census_digest": str}


def _source_census(repo: Path, source: dict[str, Any]) -> dict[str, Any]:
    if source["kind"] == REPOSITORY_EXECUTION_ROOT:
        if source["snapshot"] != {}:
            raise ValueError("repository source cannot carry snapshot")
        _safe_relative(source["repository_root"])
        census = build_physical_fit_census_v1(repo, (source["repository_root"],))
    elif source["kind"] == SEALED_EXTERNAL_EXECUTION_ROOT_SNAPSHOT:
        if source["repository_root"] != "":
            raise ValueError("snapshot source cannot carry repository root")
        _ref(source["snapshot"], SNAPSHOT_SCHEMA_V1, "execution snapshot")
        census = verify_external_execution_root_snapshot(repo, source["snapshot"])["live_census"]
    else:
        raise ValueError("unknown execution source kind")
    if canonical_digest(census) != source["source_census_digest"]:
        raise ValueError("source census identity mismatch")
    return census


def parse_physical_fit_census_v2(value: object) -> dict[str, Any]:
    fields = {key: spec for key, spec in CENSUS_FIELDS.items() if key != "execution_roots"}
    fields["execution_sources"] = [SOURCE_FIELDS]
    _exact_tree(value, fields, "physical-fit census V2")
    c = value
    if c["schema_version"] != CENSUS_SCHEMA_V2 or not c["execution_sources"]:
        raise ValueError("census V2 schema/sources invalid")
    if len({canonical_digest(source) for source in c["execution_sources"]}) != len(c["execution_sources"]):
        raise ValueError("duplicate execution source")
    for source in c["execution_sources"]:
        if source["kind"] not in {REPOSITORY_EXECUTION_ROOT, SEALED_EXTERNAL_EXECUTION_ROOT_SNAPSHOT}:
            raise ValueError("unknown execution source kind")
        if source["kind"] == REPOSITORY_EXECUTION_ROOT:
            _safe_relative(source["repository_root"])
            if source["snapshot"] != {}:
                raise ValueError("repository source cannot carry snapshot")
        else:
            if source["repository_root"] != "":
                raise ValueError("snapshot source cannot carry repository root")
            _ref(source["snapshot"], SNAPSHOT_SCHEMA_V1, "execution snapshot")
        digest = source["source_census_digest"]
        if (type(digest) is not str or len(digest) != 64
                or any(char not in "0123456789abcdef" for char in digest)):
            raise ValueError("source census digest invalid")
    proxy = {**c, "schema_version": "vixana.v6.physical-fit-census/1.0",
             "execution_roots": ["census_v2_validation"]}
    del proxy["execution_sources"]
    parse_physical_fit_census_v1(proxy)
    return c


def build_physical_fit_census_v2(repo_root: Path, sources: list[dict[str, Any]]) -> dict[str, Any]:
    repo = Path(repo_root).resolve(strict=True)
    if not sources:
        raise ValueError("execution sources required")
    parts = [_source_census(repo, source) for source in sources]
    fits = sorted((row for part in parts for row in part["fits"]), key=lambda row: row["fit_identity"])
    purposes: dict[str, int] = {}
    for part in parts:
        for purpose, count in part["by_purpose"].items():
            purposes[purpose] = purposes.get(purpose, 0) + count
    counts = {key: sum(part[key] for part in parts) for key in COUNT_KEYS}
    return parse_physical_fit_census_v2({"schema_version": CENSUS_SCHEMA_V2,
        "execution_sources": sources, "fits": fits, "by_purpose": purposes, **counts})


def verify_physical_fit_census_v2(value: object, repo_root: Path) -> None:
    c = parse_physical_fit_census_v2(value)
    if c != build_physical_fit_census_v2(repo_root, c["execution_sources"]):
        raise ValueError("census V2 reproduction mismatch")


def repository_execution_source(repo_root: Path, relative_root: str) -> dict[str, Any]:
    _safe_relative(relative_root)
    census = build_physical_fit_census_v1(repo_root, (relative_root,))
    return {"kind": REPOSITORY_EXECUTION_ROOT, "repository_root": relative_root,
            "snapshot": {}, "source_census_digest": canonical_digest(census)}


def sealed_external_execution_source(repo_root: Path, snapshot_reference: dict[str, str]) -> dict[str, Any]:
    census = verify_external_execution_root_snapshot(repo_root, snapshot_reference)["live_census"]
    return {"kind": SEALED_EXTERNAL_EXECUTION_ROOT_SNAPSHOT, "repository_root": "",
            "snapshot": snapshot_reference, "source_census_digest": canonical_digest(census)}
