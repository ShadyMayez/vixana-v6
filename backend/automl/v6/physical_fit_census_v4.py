"""Versioned census V4: unified execution-root registry, derived sources, and mandatory root-set closure.

Enforces:
1. Bound root registry projection V2 with global REGISTRY_SEALED.
2. REGISTERED_FIT_CAPABLE_ROOT_SET == CLOSED_ROOT_SET.
3. CLOSED_ROOT_SET == REPOSITORY_TREE_SEALED ∪ SNAPSHOT_BACKED ∪ VERIFIED_ZERO_FIT.
4. Census sources must derive directly from or exactly match the sealed registry root set.
5. Every physical fit record must carry an execution_root_id exactly matching its source root_id (no generic REPOSITORY).
"""

from __future__ import annotations

import hashlib
import json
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
    _read_provenance_ref,
    build_physical_fit_census_v1,
    parse_physical_fit_census_v1,
)
from .final_scientific_specification import (
    REF,
    _exact_tree,
    _json_pairs,
    _ref,
    _reject_constant,
    read_scientific_reference,
)
from .physical_fit_execution_root_registry import (
    REGISTRY_PROJECTION_SCHEMA_V2,
    REPOSITORY_MANIFEST_SCHEMA_V1,
    ZERO_FIT_PROOF_SCHEMA,
    verify_execution_root_registry,
    verify_repository_execution_root_manifest,
)

CENSUS_SCHEMA_V4 = "vixana.v6.physical-fit-census/4.0"

SEALED_REPOSITORY_EXECUTION_ROOT = "SEALED_REPOSITORY_EXECUTION_ROOT"
SEALED_EXTERNAL_EXECUTION_ROOT_SNAPSHOT = "SEALED_EXTERNAL_EXECUTION_ROOT_SNAPSHOT"
VERIFIED_ZERO_FIT_ROOT = "VERIFIED_ZERO_FIT_ROOT"

SOURCE_KINDS_V4 = {
    SEALED_REPOSITORY_EXECUTION_ROOT,
    SEALED_EXTERNAL_EXECUTION_ROOT_SNAPSHOT,
    VERIFIED_ZERO_FIT_ROOT,
}

SOURCE_FIELDS_V4 = {
    "kind": str,
    "root_id": str,
    "repository_root": str,
    "repository_manifest": dict,
    "snapshot": dict,
    "zero_fit_proof": dict,
    "source_census_digest": str,
}


def _empty_zero_fit_census(root_id: str) -> dict[str, Any]:
    return {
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


def _source_census(repo: Path, source: dict[str, Any]) -> dict[str, Any]:
    kind = source["kind"]
    if kind == SEALED_REPOSITORY_EXECUTION_ROOT:
        if source["snapshot"] != {} or source["zero_fit_proof"] != {}:
            raise ValueError("repository source cannot carry snapshot or zero-fit proof")
        _safe_relative(source["repository_root"])
        _ref(source["repository_manifest"], REPOSITORY_MANIFEST_SCHEMA_V1, "repository manifest")
        verify_repository_execution_root_manifest(repo, source["repository_manifest"])
        census = build_physical_fit_census_v1(repo, (source["repository_root"],))
    elif kind == SEALED_EXTERNAL_EXECUTION_ROOT_SNAPSHOT:
        if source["repository_root"] != "" or source["repository_manifest"] != {} or source["zero_fit_proof"] != {}:
            raise ValueError("snapshot source cannot carry repository fields or zero-fit proof")
        _ref(source["snapshot"], SNAPSHOT_SCHEMA_V1, "execution snapshot")
        census = verify_external_execution_root_snapshot(repo, source["snapshot"])["live_census"]
    elif kind == VERIFIED_ZERO_FIT_ROOT:
        if source["repository_root"] != "" or source["repository_manifest"] != {} or source["snapshot"] != {}:
            raise ValueError("zero-fit source cannot carry repository or snapshot fields")
        _ref(source["zero_fit_proof"], ZERO_FIT_PROOF_SCHEMA, "zero-fit proof")
        proof = read_scientific_reference(repo, source["zero_fit_proof"])
        if (proof["physical_started_count"] != 0 or proof["physical_finished_count"] != 0
                or proof["gate6_attempt_receipts_count"] != 0 or proof["test_only_records_count"] != 0
                or proof["model_artifacts_count"] != 0 or proof["prediction_artifacts_count"] != 0):
            raise ValueError("zero-fit proof contains real fit counts")
        census = _empty_zero_fit_census(source["root_id"])
    else:
        raise ValueError(f"unknown execution source kind: {kind}")

    if canonical_digest(census) != source["source_census_digest"]:
        raise ValueError(f"source census identity mismatch for root {source.get('root_id')}")
    return census


def parse_physical_fit_census_v4(value: object) -> dict[str, Any]:
    fields = {key: spec for key, spec in CENSUS_FIELDS.items() if key != "execution_roots"}
    fields["execution_sources"] = [SOURCE_FIELDS_V4]
    fields["root_registry"] = REF
    _exact_tree(value, fields, "physical-fit census V4")
    c = value
    if c["schema_version"] != CENSUS_SCHEMA_V4 or not c["execution_sources"]:
        raise ValueError("census V4 schema/sources invalid")
    _ref(c["root_registry"], REGISTRY_PROJECTION_SCHEMA_V2, "root registry reference")

    if len({canonical_digest(source) for source in c["execution_sources"]}) != len(c["execution_sources"]):
        raise ValueError("duplicate execution source in census V4")

    seen_root_ids: set[str] = set()
    for source in c["execution_sources"]:
        kind = source["kind"]
        rid = source["root_id"]
        if rid in seen_root_ids:
            raise ValueError(f"duplicate root_id {rid} among census sources")
        seen_root_ids.add(rid)

        if kind not in SOURCE_KINDS_V4:
            raise ValueError(f"unknown execution source kind: {kind}")
        if kind == SEALED_REPOSITORY_EXECUTION_ROOT:
            _safe_relative(source["repository_root"])
            _ref(source["repository_manifest"], REPOSITORY_MANIFEST_SCHEMA_V1, "repository manifest")
            if source["snapshot"] != {} or source["zero_fit_proof"] != {}:
                raise ValueError("repository source cannot carry snapshot or zero-fit proof")
        elif kind == SEALED_EXTERNAL_EXECUTION_ROOT_SNAPSHOT:
            if source["repository_root"] != "" or source["repository_manifest"] != {} or source["zero_fit_proof"] != {}:
                raise ValueError("snapshot source cannot carry repository root or zero-fit proof")
            _ref(source["snapshot"], SNAPSHOT_SCHEMA_V1, "execution snapshot")
        else:
            if source["repository_root"] != "" or source["repository_manifest"] != {} or source["snapshot"] != {}:
                raise ValueError("zero-fit source cannot carry repository root or snapshot")
            _ref(source["zero_fit_proof"], ZERO_FIT_PROOF_SCHEMA, "zero-fit proof")

        digest = source["source_census_digest"]
        if (type(digest) is not str or len(digest) != 64
                or any(char not in "0123456789abcdef" for char in digest)):
            raise ValueError("source census digest invalid")

    proxy = {**c, "schema_version": "vixana.v6.physical-fit-census/1.0",
             "execution_roots": ["census_v4_validation"]}
    del proxy["execution_sources"]
    del proxy["root_registry"]
    parse_physical_fit_census_v1(proxy)
    return c


def build_physical_fit_census_v4(repo_root: Path, registry_ref: dict[str, str],
                                 sources: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    repo = Path(repo_root).resolve(strict=True)
    _ref(registry_ref, REGISTRY_PROJECTION_SCHEMA_V2, "root registry")
    registry = read_scientific_reference(repo, registry_ref)
    verify_execution_root_registry(registry, repo)

    if not registry.get("registry_sealed"):
        raise PermissionError("REGISTRY_NOT_SEALED: Census V4 requires sealed execution-root registry")
    if not registry.get("all_roots_closed"):
        raise ValueError("unclosed roots in registry projection")

    closed_root_ids = list(registry["closed_root_ids"])
    closed_set = set(closed_root_ids)

    # Derive sources directly from registry if not provided
    if sources is None:
        derived_sources: list[dict[str, Any]] = []
        for rid in closed_root_ids:
            r = registry["roots"][rid]
            closure_kind = r.get("closure_kind")
            if closure_kind == "REPOSITORY_TREE_SEALED":
                rel_root = r["relative_root"]
                sub_census = build_physical_fit_census_v1(repo, (rel_root,))
                derived_sources.append({
                    "kind": SEALED_REPOSITORY_EXECUTION_ROOT,
                    "root_id": rid,
                    "repository_root": rel_root,
                    "repository_manifest": r["repository_manifest"],
                    "snapshot": {},
                    "zero_fit_proof": {},
                    "source_census_digest": canonical_digest(sub_census),
                })
            elif closure_kind == "SNAPSHOT_BACKED":
                snap_ref = r["snapshot"]
                verified_snap = verify_external_execution_root_snapshot(repo, snap_ref)
                derived_sources.append({
                    "kind": SEALED_EXTERNAL_EXECUTION_ROOT_SNAPSHOT,
                    "root_id": rid,
                    "repository_root": "",
                    "repository_manifest": {},
                    "snapshot": snap_ref,
                    "zero_fit_proof": {},
                    "source_census_digest": canonical_digest(verified_snap["live_census"]),
                })
            elif closure_kind == "VERIFIED_ZERO_FIT":
                empty_c = _empty_zero_fit_census(rid)
                derived_sources.append({
                    "kind": VERIFIED_ZERO_FIT_ROOT,
                    "root_id": rid,
                    "repository_root": "",
                    "repository_manifest": {},
                    "snapshot": {},
                    "zero_fit_proof": r["zero_fit_proof"],
                    "source_census_digest": canonical_digest(empty_c),
                })
            else:
                raise ValueError(f"unknown closure kind for root {rid}: {closure_kind}")
        sources = derived_sources
    else:
        # If sources provided explicitly, verify exact 1-to-1 match with sealed registry
        source_root_ids = {s["root_id"] for s in sources}
        if source_root_ids != closed_set:
            omitted = closed_set - source_root_ids
            extra = source_root_ids - closed_set
            raise ValueError(f"census sources root-set mismatch: omitted={omitted}, extra={extra}")

        for s in sources:
            rid = s["root_id"]
            r = registry["roots"][rid]
            closure_kind = r.get("closure_kind")
            if s["kind"] == SEALED_REPOSITORY_EXECUTION_ROOT:
                if closure_kind != "REPOSITORY_TREE_SEALED":
                    raise ValueError(f"root {rid} registry closure kind is {closure_kind}, expected REPOSITORY_TREE_SEALED")
                if s["repository_root"] != r["relative_root"]:
                    raise ValueError(f"root {rid} repository_root mismatch")
                if s["repository_manifest"] != r["repository_manifest"]:
                    raise ValueError(f"root {rid} repository_manifest mismatch")
            elif s["kind"] == SEALED_EXTERNAL_EXECUTION_ROOT_SNAPSHOT:
                if closure_kind != "SNAPSHOT_BACKED":
                    raise ValueError(f"root {rid} registry closure kind is {closure_kind}, expected SNAPSHOT_BACKED")
                if s["snapshot"] != r["snapshot"]:
                    raise ValueError(f"root {rid} snapshot mismatch")
            elif s["kind"] == VERIFIED_ZERO_FIT_ROOT:
                if closure_kind != "VERIFIED_ZERO_FIT":
                    raise ValueError(f"root {rid} registry closure kind is {closure_kind}, expected VERIFIED_ZERO_FIT")
                if s["zero_fit_proof"] != r["zero_fit_proof"]:
                    raise ValueError(f"root {rid} zero_fit_proof mismatch")
            else:
                raise ValueError(f"unknown source kind: {s['kind']}")

    # Build and audit sub-censuses
    parts = []
    for source in sources:
        part = _source_census(repo, source)
        rid = source["root_id"]
        # Audit each fit record: execution_root_id must equal source root_id
        for fit in part["fits"]:
            if source["kind"] == SEALED_EXTERNAL_EXECUTION_ROOT_SNAPSHOT:
                snap_doc = read_scientific_reference(repo, source["snapshot"])
                tree_root = repo / snap_doc["tree_relative_path"]
                orig_name = Path(snap_doc["source_absolute_root_identity"]).name
                rel_path = Path(fit["start"]["path"]).relative_to(orig_name)
                start_path = tree_root / rel_path
                raw = start_path.read_bytes()
                if hashlib.sha256(raw).hexdigest() != fit["start"]["raw_sha256"]:
                    raise ValueError("snapshot fit record raw hash mismatch")
                start_rec = json.loads(raw, object_pairs_hook=_json_pairs, parse_constant=_reject_constant)
            else:
                start_rec = _read_provenance_ref(repo, fit["start"])
            fit_rid = start_rec.get("execution_root_id")
            if not fit_rid or fit_rid == "REPOSITORY" or fit_rid != rid:
                raise ValueError(
                    f"FIT_EXECUTION_ROOT_MISMATCH: fit {fit.get('fit_identity')} has "
                    f"execution_root_id='{fit_rid}', expected unique registered root_id='{rid}'"
                )
            if source["kind"] == SEALED_REPOSITORY_EXECUTION_ROOT:
                work_dir = Path(start_rec["work_dir_identity"]).resolve(strict=False)
                expected_dir = (repo / source["repository_root"]).resolve(strict=False)
                try:
                    if work_dir != expected_dir and not work_dir.is_relative_to(expected_dir):
                        raise ValueError(f"fit {fit.get('fit_identity')} located outside root {expected_dir}")
                except ValueError:
                    raise ValueError(f"fit {fit.get('fit_identity')} located outside root {expected_dir}")
        parts.append(part)

    fits = sorted((row for part in parts for row in part["fits"]), key=lambda row: row["fit_identity"])
    fit_identities = [f["fit_identity"] for f in fits]
    if len(fit_identities) != len(set(fit_identities)):
        raise ValueError("duplicate fit_identity across execution sources")

    purposes: dict[str, int] = {}
    for part in parts:
        for purpose, count in part["by_purpose"].items():
            purposes[purpose] = purposes.get(purpose, 0) + count
    counts = {key: sum(part[key] for part in parts) for key in COUNT_KEYS}

    return parse_physical_fit_census_v4({
        "schema_version": CENSUS_SCHEMA_V4,
        "root_registry": registry_ref,
        "execution_sources": sources,
        "fits": fits,
        "by_purpose": purposes,
        **counts,
    })


def verify_physical_fit_census_v4(value: object, repo_root: Path) -> None:
    c = parse_physical_fit_census_v4(value)
    repo = Path(repo_root).resolve(strict=True)
    reproduced = build_physical_fit_census_v4(repo, c["root_registry"], c["execution_sources"])
    if c != reproduced:
        raise ValueError("census V4 reproduction mismatch")
