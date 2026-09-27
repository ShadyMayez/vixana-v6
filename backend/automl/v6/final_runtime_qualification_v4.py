"""Qualification V4: exact current evidence plus one verified historical lineage."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .canonical import canonical_digest
from .final_runtime_qualification_lineage import (
    LINEAGE_SCHEMA, parse_qualification_lineage, verify_qualification_lineage,
)
from .final_runtime_qualification_v2 import (
    COUNT_KEYS, EVIDENCE_NAMES, QUALIFICATION_FIELDS,
    _parse_final_runtime_qualification_version,
)
from .final_scientific_specification import (
    REF, _equals, _json_pairs, _ref, _reject_constant, read_scientific_reference,
)
from .physical_fit_census_v2 import (
    CENSUS_SCHEMA_V2, parse_physical_fit_census_v2, verify_physical_fit_census_v2,
)
from .runtime_source_identity import build_runtime_source_manifest

QUALIFICATION_SCHEMA_V4 = "vixana.v6.final-successor-runtime-qualification/4.0"
CURRENT_EVIDENCE_NAMES = EVIDENCE_NAMES[:EVIDENCE_NAMES.index("pre8_r2_supersession")]
QUALIFICATION_V4_FIELDS = {
    **{key: value for key, value in QUALIFICATION_FIELDS.items() if key != "evidence"},
    "evidence": {name: REF for name in CURRENT_EVIDENCE_NAMES},
    "qualification_lineage": REF,
}


def parse_final_runtime_qualification_v4(value: object) -> dict[str, Any]:
    q = _parse_final_runtime_qualification_version(
        value, QUALIFICATION_SCHEMA_V4, CENSUS_SCHEMA_V2, QUALIFICATION_V4_FIELDS)
    _ref(q["qualification_lineage"], LINEAGE_SCHEMA, "qualification lineage")
    return q


def parse_final_runtime_qualification_v4_json(raw: bytes | str) -> dict[str, Any]:
    return parse_final_runtime_qualification_v4(
        json.loads(raw, object_pairs_hook=_json_pairs, parse_constant=_reject_constant))


def verify_final_runtime_qualification_v4(value: object, census: object,
                                          runtime_manifest: object,
                                          lineage: object | None = None,
                                          *, repo_root: Path | None = None,
                                          lineage_root: Path | None = None) -> None:
    q = parse_final_runtime_qualification_v4(value)
    if q["artifact_classification"] == "FINAL_RUNTIME_QUALIFICATION" and repo_root is None:
        raise ValueError("final qualification requires trusted root verification")
    c = parse_physical_fit_census_v2(census)
    if type(runtime_manifest) is not dict or runtime_manifest.get("schema_version") != "vixana.v6.runtime-source-identity-manifest/2.0":
        raise ValueError("runtime manifest required")
    payload = {key: item for key, item in runtime_manifest.items() if key != "canonical_digest"}
    identity = canonical_digest(payload)
    _equals(runtime_manifest.get("canonical_digest"), identity, "runtime manifest digest")
    _equals(q["runtime_source_identity"], identity, "qualified runtime identity")
    _equals(q["runtime_source_file_count"], len(runtime_manifest["files"]), "qualified runtime file count")
    _equals(q["evidence"]["runtime_identity_manifest"]["canonical_digest"], identity,
            "runtime manifest reference")
    _equals(q["physical_fit_provenance"]["census"]["canonical_digest"], canonical_digest(c), "census digest")
    for key in (*COUNT_KEYS, "by_purpose"):
        _equals(q["physical_fit_provenance"][key], c[key], f"qualification census {key}")
    if repo_root is not None:
        root = Path(repo_root).resolve(strict=True)
        if build_runtime_source_manifest(root) != runtime_manifest:
            raise ValueError("runtime source changed")
        if read_scientific_reference(root, q["physical_fit_provenance"]["census"]) != c:
            raise ValueError("bound census substituted")
        verify_physical_fit_census_v2(c, root)
        if read_scientific_reference(root, q["evidence"]["runtime_identity_manifest"]) != runtime_manifest:
            raise ValueError("bound runtime manifest substituted")
        for ref in q["evidence"].values():
            read_scientific_reference(root, ref)
        bound_lineage = read_scientific_reference(root, q["qualification_lineage"])
        if (q["artifact_classification"] == "FINAL_RUNTIME_QUALIFICATION"
                and bound_lineage["artifact_classification"] != "FINAL_QUALIFICATION_LINEAGE"):
            raise ValueError("final qualification requires final lineage")
        if lineage is not None:
            _equals(bound_lineage, lineage, "bound lineage substituted")
        lineage = bound_lineage
        verify_qualification_lineage(lineage, root, target_runtime={
            "identity": identity, "file_count": len(runtime_manifest["files"])})
    else:
        if lineage is None:
            raise ValueError("lineage required")
        parsed = parse_qualification_lineage(lineage)
        if (q["artifact_classification"] == "FINAL_RUNTIME_QUALIFICATION"
                and parsed["artifact_classification"] != "FINAL_QUALIFICATION_LINEAGE"):
            raise ValueError("final qualification requires final lineage")
        _equals(q["qualification_lineage"]["canonical_digest"], canonical_digest(parsed), "lineage digest")
        _equals(parsed["head_runtime"], {"identity": identity, "file_count": len(runtime_manifest["files"])},
                "lineage head runtime")
        if lineage_root is None:
            raise ValueError("lineage trusted root required")
        bound_lineage = read_scientific_reference(lineage_root, q["qualification_lineage"])
        _equals(bound_lineage, parsed, "bound lineage substituted")
        verify_qualification_lineage(parsed, lineage_root, target_runtime={
            "identity": identity, "file_count": len(runtime_manifest["files"])})


def build_final_runtime_qualification_v4(template: dict[str, Any], census: object,
                                         census_reference: dict[str, str],
                                         runtime_manifest: dict[str, Any],
                                         runtime_manifest_reference: dict[str, str],
                                         lineage_reference: dict[str, str],
                                         *, repo_root: Path) -> dict[str, Any]:
    root = Path(repo_root).resolve(strict=True)
    line = read_scientific_reference(root, lineage_reference)
    verify_qualification_lineage(line, root, target_runtime={
        "identity": runtime_manifest["canonical_digest"],
        "file_count": len(runtime_manifest["files"])})
    c = parse_physical_fit_census_v2(census)
    q = dict(template)
    p = dict(q["physical_fit_provenance"])
    p.update({key: c[key] for key in (*COUNT_KEYS, "by_purpose")})
    p["census"] = census_reference
    q["physical_fit_provenance"] = p
    q["runtime_source_identity"] = runtime_manifest["canonical_digest"]
    q["runtime_source_file_count"] = len(runtime_manifest["files"])
    q["evidence"] = {**q["evidence"], "runtime_identity_manifest": runtime_manifest_reference}
    q["qualification_lineage"] = lineage_reference
    verify_final_runtime_qualification_v4(q, c, runtime_manifest, line, repo_root=root)
    return q
