"""Qualification V3 binds durable Census V2 without changing scientific values."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .canonical import canonical_digest
from .final_runtime_qualification_v2 import (
    COUNT_KEYS, _parse_final_runtime_qualification_version,
)
from .final_scientific_specification import _equals, _json_pairs, _reject_constant, read_scientific_reference
from .physical_fit_census_v2 import CENSUS_SCHEMA_V2, parse_physical_fit_census_v2, verify_physical_fit_census_v2
from .runtime_source_identity import build_runtime_source_manifest

QUALIFICATION_SCHEMA_V3 = "vixana.v6.final-successor-runtime-qualification/3.0"


def parse_final_runtime_qualification_v3(value: object) -> dict[str, Any]:
    return _parse_final_runtime_qualification_version(value, QUALIFICATION_SCHEMA_V3, CENSUS_SCHEMA_V2)


def parse_final_runtime_qualification_v3_json(raw: bytes | str) -> dict[str, Any]:
    return parse_final_runtime_qualification_v3(json.loads(raw, object_pairs_hook=_json_pairs,
                                                           parse_constant=_reject_constant))


def verify_final_runtime_qualification_v3(value: object, census: object, runtime_manifest: object,
                                           *, repo_root: Path | None = None) -> None:
    q = parse_final_runtime_qualification_v3(value)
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


def build_final_runtime_qualification_v3(template: dict[str, Any], census: object,
                                         census_reference: dict[str, str], runtime_manifest: dict[str, Any],
                                         runtime_manifest_reference: dict[str, str],
                                         *, repo_root: Path | None = None) -> dict[str, Any]:
    c = parse_physical_fit_census_v2(census)
    q = dict(template)
    p = dict(q["physical_fit_provenance"])
    p.update({key: c[key] for key in (*COUNT_KEYS, "by_purpose")})
    p["census"] = census_reference
    q["physical_fit_provenance"] = p
    q["runtime_source_identity"] = runtime_manifest["canonical_digest"]
    q["runtime_source_file_count"] = len(runtime_manifest["files"])
    q["evidence"] = {**q["evidence"], "runtime_identity_manifest": runtime_manifest_reference}
    verify_final_runtime_qualification_v3(q, c, runtime_manifest, repo_root=repo_root)
    return q
