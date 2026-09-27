"""Strict historical lineage for successor runtime qualification.

The fixed bootstrap prefix binds the heterogeneous pre-PRE15 records. New
failures and remediations use stable event schemas and predecessor references;
their step identifiers do not change this parser.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path, PurePosixPath
from typing import Any

from .canonical import canonical_digest
from .final_scientific_specification import (
    REF, _digest, _equals, _exact_tree, _identity, _json_pairs, _ref,
    _reject_constant, read_scientific_reference,
)
from .sealed_artifact import require_no_symlink_components

LINEAGE_SCHEMA = "vixana.v6.final-runtime-qualification-lineage/1.0"
FAILURE_SCHEMA = "vixana.v6.qualification-failure-lineage-event/1.0"
REMEDIATION_SCHEMA = "vixana.v6.runtime-remediation-lineage-event/1.0"
LEGACY_REPORT_SCHEMA = "vixana.v6.legacy-s24c-markdown-failure/1.0"
RUNTIME = {"identity": str, "file_count": int}
EVENT = {
    "sequence": int, "event_kind": str, "step_id": str, "classification": str,
    "artifact": REF, "previous_artifact": (dict),
    "runtime_before": RUNTIME, "runtime_after": RUNTIME,
    "scientific_behavior_changed": bool, "statistical_method_changed": bool,
    "s24c_frozen": bool,
}
LINEAGE = {
    "schema_version": str, "artifact_classification": str,
    "scientific_authority": bool, "execution_authority": bool,
    "events": [EVENT], "head_runtime": RUNTIME,
}

# Sealed migration anchor. Extending the chain never changes these entries.
# The tuple is (kind, step, immutable path, raw SHA256).
BOOTSTRAP = (
    ("HISTORICAL_RUNTIME_QUALIFICATION_PASS", "G6-S24C-Q1-R8", "backend/outputs/successor_preparation/q1_r8/final_successor_runtime_qualification_v1.json", "8ca3914be5f45c88b47dbdb230706a9aea6a36b3adaca51dedb8207b2fbad4aa"),
    ("SCIENTIFIC_FREEZE_FAILURE", "G6-S24C-FINAL-FREEZE", "docs/architecture/v6/audits/g6_s24c_final_scientific_freeze_blocked_schema.md", "20bb58e26aab06f55dba6bcbe3ec3fe1d8b94b55b0e7bf9bcddf4940ee00e59a"),
    ("CONTRACT_REMEDIATION", "G6-S24C-PRE10", "backend/outputs/successor_preparation/pre10/runtime_transition.json", "28fc4fad31c5b217093a025f51d40706b7cfe9dd024052b3045e818820ecba74"),
    ("QUALIFICATION_FAILURE", "G6-S24C-Q1-R9", "backend/outputs/successor_preparation/q1_r9/q1_r9_failure_report.json", "b67145e63a0a5a089d2586d450448b2146e1a9e5e32b92421c2e5e029a2df438"),
    ("RUNTIME_REMEDIATION", "G6-S24C-PRE11", "backend/outputs/successor_preparation/pre11/q1_r9_historical_transition_final_verified.json", "3031c8277d30ec9620eb862e659a66cbaac6accd4e80834a78fd546a79f0706a"),
    ("QUALIFICATION_FAILURE", "G6-S24C-Q1-R10", "backend/outputs/successor_preparation/q1_r10/early_qualification_record_capability_failure.json", "c3a032c48abfa6658b65465efc0c7098ff2cef585d02e25aa4d68ee98f29d49d"),
    ("CONTRACT_REMEDIATION", "G6-S24C-PRE12", "backend/outputs/successor_preparation/pre12/pre12_runtime_transition.json", "328d9a9144a6db5325947d8ac8f0f291bc6ef65257df62c0354c69b3f95973b6"),
    ("SECURITY_STOP", "G6-S24C-PRE12", "backend/outputs/successor_preparation/pre12/pre12_security_review_stop.json", "01a9621d2805073631e1e4fb4ac50acd5286d2127599eeb2d326391c0c2da712"),
    ("RUNTIME_REMEDIATION", "G6-S24C-PRE13", "backend/outputs/successor_preparation/pre13/pre13_runtime_transition.json", "a4a6184c51010a2010e63f20933530ff56db8956c40bd334668d9b2b7351377f"),
    ("QUALIFICATION_FAILURE", "G6-S24C-Q1-R11", "backend/outputs/successor_preparation/q1_r11/early_census_root_contract_failure.json", "2519fa5275f42dfcdde704931f93b723d73fc0bd4a9e5b5ad0cba06a3ba2dddb"),
    ("RUNTIME_REMEDIATION", "G6-S24C-PRE14", "backend/outputs/successor_preparation/pre14/pre14_runtime_transition.json", "ceb1528e0eac725036f2ddd26e42f0cc1707579d0181642e274740af98d8655e"),
    ("QUALIFICATION_FAILURE", "G6-S24C-Q1-R12", "backend/outputs/successor_preparation/q1_r12/early_qualification_v3_evidence_contract_failure.json", "362982dd2b6344ec1e56e8b48ace2529a255c189515d81feb58bcde859024bda"),
)


def _runtime(identity: str, count: int) -> dict[str, Any]:
    _digest(identity, "lineage runtime")
    if type(count) is not int or count <= 0:
        raise ValueError("lineage runtime file count")
    return {"identity": identity, "file_count": count}


def _manifest_runtime(manifest: dict[str, Any]) -> dict[str, Any]:
    _equals(manifest.get("schema_version"),
            "vixana.v6.runtime-source-identity-manifest/2.0",
            "lineage runtime manifest schema")
    payload = {key: value for key, value in manifest.items() if key != "canonical_digest"}
    _equals(manifest.get("canonical_digest"), canonical_digest(payload),
            "lineage runtime manifest canonical identity")
    files = manifest.get("files")
    if type(files) is not list or not files:
        raise ValueError("lineage runtime manifest files missing")
    names = []
    for row in files:
        if type(row) is not dict or set(row) != {"path", "raw_sha256"}:
            raise ValueError("lineage runtime manifest row shape")
        _digest(row["raw_sha256"], "lineage runtime source raw")
        name = row["path"]
        if type(name) is not str:
            raise ValueError("lineage runtime path type")
        path = PurePosixPath(name)
        if (path.is_absolute() or str(path) != name or not name.endswith(".py")
                or "\\" in name or "latest" in name.lower()
                or any(part in (".", "..", "") for part in name.split("/"))):
            raise ValueError("lineage runtime path unsafe")
        names.append(name)
    if names != sorted(set(names)):
        raise ValueError("lineage runtime manifest paths unordered or duplicated")
    return _runtime(manifest["canonical_digest"], len(files))


def _safe_ref(root: Path, path: str, schema: str) -> dict[str, str]:
    candidate = root / path
    require_no_symlink_components(candidate)
    if not candidate.resolve(strict=True).is_relative_to(root.resolve(strict=True)):
        raise ValueError("lineage path escapes root")
    raw = candidate.read_bytes()
    if schema == LEGACY_REPORT_SCHEMA:
        digest = hashlib.sha256(raw).hexdigest()
    else:
        obj = json.loads(raw, object_pairs_hook=_json_pairs, parse_constant=_reject_constant)
        digest = canonical_digest({k: v for k, v in obj.items() if k != "canonical_digest"})
    return {"schema_version": schema, "path": path, "canonical_digest": digest,
            "raw_sha256": hashlib.sha256(raw).hexdigest()}


def _read_artifact(root: Path, ref: dict[str, str]) -> dict[str, Any] | str:
    if ref["schema_version"] != LEGACY_REPORT_SCHEMA:
        return read_scientific_reference(root, ref)
    _ref(ref, LEGACY_REPORT_SCHEMA, "legacy report")
    base = Path(root).resolve(strict=True)
    path = base / ref["path"]
    require_no_symlink_components(path)
    actual = path.resolve(strict=True)
    if not actual.is_relative_to(base) or not actual.is_file():
        raise ValueError("lineage legacy path escapes root")
    if actual.stat().st_size > 32 * 1024 * 1024:
        raise ValueError("lineage legacy artifact too large")
    raw = actual.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != ref["raw_sha256"] or digest != ref["canonical_digest"]:
        raise ValueError("lineage legacy identity mismatch")
    return raw.decode("utf-8")


def _verify_q1r8_evidence(root: Path, artifact: dict[str, Any]) -> None:
    """V1 carried raw-only references; keep its full evidence graph byte-bound."""
    refs = artifact.get("evidence", {})
    if type(refs) is not dict or len(refs) != 31:
        raise ValueError("Q1-R8 evidence graph incomplete")
    for name, ref in refs.items():
        if type(ref) is not dict or set(ref) not in (
                {"path", "raw_sha256"}, {"path", "raw_sha256", "canonical_digest"}):
            raise ValueError(f"Q1-R8 evidence {name} missing")
        path = ref["path"]
        if type(path) is not str or not path or path.startswith("/") or "\\" in path or "latest" in path.lower() or any(part in (".", "..", "") for part in path.split("/")):
            raise ValueError("Q1-R8 evidence path unsafe")
        _digest(ref["raw_sha256"], "Q1-R8 evidence raw")
        candidate = root / path
        require_no_symlink_components(candidate)
        actual = candidate.resolve(strict=True)
        if not actual.is_relative_to(root) or not actual.is_file():
            raise ValueError("Q1-R8 evidence escapes root")
        if actual.stat().st_size > 32 * 1024 * 1024:
            raise ValueError("Q1-R8 evidence artifact too large")
        if hashlib.sha256(actual.read_bytes()).hexdigest() != ref["raw_sha256"]:
            raise ValueError("Q1-R8 evidence raw identity mismatch")


def _legacy_meaning(index: int, artifact: dict[str, Any] | str) -> tuple[str, dict[str, Any], dict[str, Any]]:
    """Extract factual classification and runtime edges from the pinned prefix."""
    if index == 0:
        a = artifact
        _equals(a["step_id"], BOOTSTRAP[index][1], "historical step")
        _equals(a["classification"], "FINAL_RUNTIME_QUALIFIED_PRE_S24C", "historical pass")
        _equals(a["s24c_frozen"], False, "historical freeze state")
        r = _runtime(a["runtime_source_identity"], a["runtime_source_file_count"])
        return a["classification"], r, r
    if index == 1:
        if not isinstance(artifact, str) or "FINAL_CLASSIFICATION: SCIENTIFIC_SPECIFICATION_SCHEMA_INCOMPLETE" not in artifact:
            raise ValueError("legacy S24C report classification")
        r = _runtime("2413a59edbc0316df597d4ae820f4f77df23b38e4699df3607811ba686bec021", 76)
        return "SCIENTIFIC_SPECIFICATION_SCHEMA_INCOMPLETE", r, r
    a = artifact
    if index == 4:  # PRE11 has no step/count fields; its immutable final form is pinned.
        _equals(a["q1_r9_classification"], "FINAL_RUNTIME_QUALIFICATION_FAILED_REMEDIATION_REQUIRED", "PRE11 predecessor")
        _equals(a["q1_r9_converted_to_pass"], False, "PRE11 conversion")
        return a["reason"], _runtime(a["old_runtime_source_identity"], 77), _runtime(a["new_runtime_source_identity"], 78)
    _equals(a["step_id"], BOOTSTRAP[index][1], "historical step")
    if index in {2, 6, 8, 10}:
        _equals(a["scientific_treatment_behavior_changed"], False, "historical scientific change")
        _equals(a["s24c_frozen"], False, "historical freeze state")
        if index == 2:
            _equals(a["statistical_method_changed"], False, "PRE10 statistics")
        else:
            _equals(a["statistical_method_changed"], False, "historical statistics")
        return a["reason"], _runtime(a["old_runtime_source_identity"], a["old_runtime_source_file_count"]), _runtime(a["new_runtime_source_identity"], a["new_runtime_source_file_count"])
    if index == 7:
        _equals(a["final_classification"], "SECURITY_BLOCKER_REMAINS", "security stop")
        r = _runtime(a["sealed_runtime_source_identity"], a["sealed_runtime_file_count"])
        return a["final_classification"], r, r
    if index == 3:
        _equals(a["step_status"], "FAIL", "Q1-R9 status")
        classification = "FINAL_RUNTIME_QUALIFICATION_FAILED_REMEDIATION_REQUIRED"
    elif index == 11:
        _equals(a["step_status"], "FAIL", "Q1-R12 status")
        classification = a["final_classification"]
    else:
        classification = a["classification"]
    _equals(classification, "FINAL_RUNTIME_QUALIFICATION_FAILED_REMEDIATION_REQUIRED", "historical failure")
    r = _runtime(a["runtime_source_identity"], a["runtime_source_file_count"])
    return classification, r, r


def parse_qualification_lineage(value: object) -> dict[str, Any]:
    _exact_tree(value, LINEAGE, "qualification lineage")
    line = value
    _equals(line["schema_version"], LINEAGE_SCHEMA, "lineage schema")
    if line["artifact_classification"] not in {"DEVELOPMENT_TEST", "NONFINAL_ENGINEERING_BASELINE", "FINAL_QUALIFICATION_LINEAGE"}:
        raise ValueError("lineage classification")
    _equals(line["scientific_authority"], False, "lineage scientific authority")
    _equals(line["execution_authority"], False, "lineage execution authority")
    if len(line["events"]) < len(BOOTSTRAP):
        raise ValueError("lineage truncated bootstrap")
    for i, event in enumerate(line["events"]):
        _equals(event["sequence"], i, "lineage sequence")
        _identity(event["step_id"], "lineage step")
        _identity(event["classification"], "lineage classification")
        _ref(event["artifact"], event["artifact"]["schema_version"], "lineage artifact")
        if i == 0:
            _equals(event["previous_artifact"], {}, "lineage genesis predecessor")
        else:
            _exact_tree(event["previous_artifact"], REF, "lineage predecessor")
            _equals(event["previous_artifact"], line["events"][i-1]["artifact"], "lineage immediate predecessor")
        for key in ("runtime_before", "runtime_after"):
            _runtime(event[key]["identity"], event[key]["file_count"])
        if event["scientific_behavior_changed"] or event["statistical_method_changed"] or event["s24c_frozen"]:
            raise ValueError("lineage scientific/freeze state changed")
    _runtime(line["head_runtime"]["identity"], line["head_runtime"]["file_count"])
    _equals(line["head_runtime"], line["events"][-1]["runtime_after"], "lineage head")
    return line


def parse_qualification_lineage_json(raw: bytes | str) -> dict[str, Any]:
    return parse_qualification_lineage(json.loads(raw, object_pairs_hook=_json_pairs, parse_constant=_reject_constant))


def verify_qualification_lineage(value: object, repo_root: Path, *, target_runtime: dict[str, Any] | None = None) -> None:
    line = parse_qualification_lineage(value)
    root = Path(repo_root).resolve(strict=True)
    seen_raw: set[str] = set()
    prior = None
    for i, event in enumerate(line["events"]):
        ref = event["artifact"]
        if ref["raw_sha256"] in seen_raw:
            raise ValueError("duplicate lineage artifact")
        seen_raw.add(ref["raw_sha256"])
        artifact = _read_artifact(root, ref)
        if i < len(BOOTSTRAP):
            kind, step, path, sha = BOOTSTRAP[i]
            _equals((event["event_kind"], event["step_id"], ref["path"], ref["raw_sha256"]),
                    (kind, step, path, sha), "lineage bootstrap identity/order")
            classification, before, after = _legacy_meaning(i, artifact)
            if i == 0:
                _verify_q1r8_evidence(root, artifact)
        else:
            if type(artifact) is not dict:
                raise ValueError("future lineage event must be JSON")
            expected_schema = (
                FAILURE_SCHEMA if event["event_kind"] in {
                    "QUALIFICATION_FAILURE", "SECURITY_STOP", "SCIENTIFIC_FREEZE_FAILURE"}
                else REMEDIATION_SCHEMA if event["event_kind"] in {
                    "RUNTIME_REMEDIATION", "SECURITY_REMEDIATION", "CONTRACT_REMEDIATION"}
                else ref["schema_version"]
                if event["event_kind"] == "HISTORICAL_RUNTIME_QUALIFICATION_PASS"
                and ref["schema_version"] in {
                    "vixana.v6.final-successor-runtime-qualification/4.0",
                    "vixana.v6.final-successor-runtime-qualification/5.0",
                    "vixana.v6.final-successor-runtime-qualification/6.0",
                }
                else None)
            if expected_schema is None or ref["schema_version"] != expected_schema:
                raise ValueError("unknown future event shape/kind")
            if event["event_kind"] == "HISTORICAL_RUNTIME_QUALIFICATION_PASS":
                _verify_historical_pass(artifact, event, root, line["events"][:i])
                classification = artifact["classification"]
                before = after = _runtime(artifact["runtime_source_identity"],
                                          artifact["runtime_source_file_count"])
            else:
                _verify_future_artifact(artifact, event, expected_schema, root,
                                        line["events"][i-1])
                classification = artifact["classification"]
                before, after = artifact["runtime_before"], artifact["runtime_after"]
        _equals(event["classification"], classification, "lineage classification")
        _equals(event["runtime_before"], before, "lineage runtime before")
        _equals(event["runtime_after"], after, "lineage runtime after")
        if prior is not None:
            _equals(before, prior, "lineage runtime continuity")
        prior = after
    _equals(line["head_runtime"], prior, "lineage head runtime")
    if target_runtime is not None:
        _equals(line["head_runtime"], target_runtime, "qualified lineage runtime")


def _verify_historical_pass(artifact: dict[str, Any], event: dict[str, Any],
                            root: Path, preceding_events: list[dict[str, Any]]) -> None:
    from .final_runtime_qualification_v2 import COUNT_KEYS
    if artifact.get("schema_version") == "vixana.v6.final-successor-runtime-qualification/6.0":
        from .final_runtime_qualification_v6 import parse_final_runtime_qualification_v6 as parse_qual
        from .physical_fit_census_v4 import parse_physical_fit_census_v4 as parse_census
    elif artifact.get("schema_version") == "vixana.v6.final-successor-runtime-qualification/5.0":
        from .final_runtime_qualification_v5 import parse_final_runtime_qualification_v5 as parse_qual
        from .physical_fit_census_v3 import parse_physical_fit_census_v3 as parse_census
    else:
        from .final_runtime_qualification_v4 import parse_final_runtime_qualification_v4 as parse_qual
        from .physical_fit_census_v2 import parse_physical_fit_census_v2 as parse_census

    q = parse_qual(artifact)
    _equals(q["artifact_classification"], "FINAL_RUNTIME_QUALIFICATION",
            "historical qualification artifact class")
    _equals(q["step_id"], event["step_id"], "historical qualification step")
    _equals(q["classification"], "FINAL_RUNTIME_QUALIFIED_PRE_S24C",
            "historical qualification classification")
    _equals(q["s24c_frozen"], False, "historical qualification freeze state")
    for evidence_ref in q["evidence"].values():
        read_scientific_reference(root, evidence_ref)
    census = parse_census(
        read_scientific_reference(root, q["physical_fit_provenance"]["census"]))
    manifest = read_scientific_reference(root, q["evidence"]["runtime_identity_manifest"])
    manifest_runtime = _manifest_runtime(manifest)
    _equals(q["runtime_source_identity"], manifest_runtime["identity"],
            "historical qualification runtime")
    _equals(q["runtime_source_file_count"], manifest_runtime["file_count"],
            "historical qualification file count")
    for key in (*COUNT_KEYS, "by_purpose"):
        _equals(q["physical_fit_provenance"][key], census[key],
                f"historical qualification census {key}")
    prior = read_scientific_reference(root, q["qualification_lineage"])
    _equals(prior["artifact_classification"], "FINAL_QUALIFICATION_LINEAGE",
            "historical qualification lineage class")
    _equals(prior["events"], preceding_events, "historical qualification predecessor chain")
    _equals(prior["head_runtime"], event["runtime_before"],
            "historical qualification predecessor runtime")
    verify_qualification_lineage(prior, root, target_runtime=event["runtime_before"])


def _verify_future_artifact(a: dict[str, Any], event: dict[str, Any], schema: str,
                            root: Path, predecessor: dict[str, Any]) -> None:
    common = {"schema_version": str, "event_kind": str, "step_id": str,
              "classification": str, "predecessor": REF,
              "runtime_before": RUNTIME, "runtime_after": RUNTIME,
              "scientific_behavior_changed": bool, "statistical_method_changed": bool,
              "s24c_frozen": bool}
    if schema == FAILURE_SCHEMA:
        fields = {**common, "failure_status": str, "converted_to_pass": bool}
    else:
        fields = {**common, "reason": str, "previous_failure_classification": str,
                  "previous_failure_invalidated": bool, "previous_failure_converted_to_pass": bool,
                  "previous_remediation_invalidated": bool, "new_q1_qualification_required": bool,
                  "new_runtime_manifest": REF}
    _exact_tree(a, fields, "future lineage artifact")
    _equals(a["schema_version"], schema, "future event schema")
    for key in ("event_kind", "step_id", "classification"):
        _equals(a[key], event[key], f"future event {key}")
    _equals(a["predecessor"], event["previous_artifact"], "future event predecessor")
    for key in ("runtime_before", "runtime_after"):
        _equals(a[key], event[key], f"future event {key}")
    for key in ("scientific_behavior_changed", "statistical_method_changed", "s24c_frozen"):
        _equals(a[key], False, f"future event {key}")
    if schema == FAILURE_SCHEMA:
        _equals(a["failure_status"], "FAIL", "future failure status")
        _equals(a["converted_to_pass"], False, "future failure conversion")
        if event["event_kind"] == "SCIENTIFIC_FREEZE_FAILURE":
            if (not a["classification"].startswith("SCIENTIFIC_")
                    or any(word in a["classification"].split("_") for word in
                           ("PASS", "QUALIFIED", "FROZEN", "SUCCEEDED"))):
                raise ValueError("future scientific freeze failure classification")
        elif event["event_kind"] == "SECURITY_STOP":
            _equals(a["classification"], "SECURITY_BLOCKER_REMAINS", "security stop classification")
        elif event["event_kind"] == "QUALIFICATION_FAILURE":
            if any(word in a["classification"].split("_") for word in ("PASS", "QUALIFIED", "FROZEN", "SUCCEEDED")):
                raise ValueError("future qualification failure cannot have success classification")
            _identity(a["classification"], "future qualification failure classification")
        _equals(a["runtime_before"], a["runtime_after"], "failure runtime stability")
    else:
        _equals(a["classification"], a["reason"], "remediation reason")
        if predecessor["event_kind"] not in {
                "QUALIFICATION_FAILURE", "SECURITY_STOP", "SCIENTIFIC_FREEZE_FAILURE"}:
            raise ValueError("remediation predecessor kind")
        _equals(a["previous_failure_classification"], predecessor["classification"],
                "remediation failure classification")
        for key in ("previous_failure_invalidated", "previous_failure_converted_to_pass", "previous_remediation_invalidated"):
            _equals(a[key], False, key)
        _equals(a["new_q1_qualification_required"], True, "remediation requires Q1")
        if a["runtime_before"] == a["runtime_after"]:
            raise ValueError("remediation must change runtime")
        _ref(a["new_runtime_manifest"], "vixana.v6.runtime-source-identity-manifest/2.0",
             "remediation runtime manifest")
        manifest = read_scientific_reference(root, a["new_runtime_manifest"])
        _equals(a["runtime_after"], _manifest_runtime(manifest),
                "remediation manifest runtime")


def build_qualification_lineage(events: list[dict[str, Any]], repo_root: Path,
                                *, classification: str = "DEVELOPMENT_TEST") -> dict[str, Any]:
    if not events:
        raise ValueError("lineage events required")
    line = {"schema_version": LINEAGE_SCHEMA, "artifact_classification": classification,
            "scientific_authority": False, "execution_authority": False,
            "events": events, "head_runtime": events[-1]["runtime_after"]}
    verify_qualification_lineage(line, repo_root)
    return line


def make_lineage_reference(repo_root: Path, path: str, schema: str) -> dict[str, str]:
    """Create a raw/canonical reference; verification still reopens the file."""
    return _safe_ref(Path(repo_root), path, schema)


def build_bootstrap_events(repo_root: Path) -> list[dict[str, Any]]:
    """Materialize the sealed heterogeneous history without caller-supplied facts."""
    root = Path(repo_root).resolve(strict=True)
    events: list[dict[str, Any]] = []
    for i, (kind, step, path, raw_sha) in enumerate(BOOTSTRAP):
        if i == 1:
            schema = LEGACY_REPORT_SCHEMA
        else:
            candidate = root / path
            require_no_symlink_components(candidate)
            obj = json.loads(candidate.read_bytes(), object_pairs_hook=_json_pairs, parse_constant=_reject_constant)
            schema = obj["schema_version"]
        ref = _safe_ref(root, path, schema)
        _equals(ref["raw_sha256"], raw_sha, "bootstrap raw identity")
        classification, before, after = _legacy_meaning(i, _read_artifact(root, ref))
        events.append({"sequence": i, "event_kind": kind, "step_id": step,
                       "classification": classification, "artifact": ref,
                       "previous_artifact": events[-1]["artifact"] if events else {},
                       "runtime_before": before, "runtime_after": after,
                       "scientific_behavior_changed": False,
                       "statistical_method_changed": False, "s24c_frozen": False})
    build_qualification_lineage(events, root)
    return events
