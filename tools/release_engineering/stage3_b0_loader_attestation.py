"""Bind isolated B0 loader observations to pinned source, folds, and slots.

This is local read-only provenance, not dataset admission or worker custody.
The probe does the actual loading inside bubblewrap; this module rejects stale,
substituted, or overstated observations before forming a canonical manifest.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import subprocess

from backend.automl.v6.canonical import canonical_digest
from tools.release_engineering.stage3_b0_loader_probe import _semantic_row, _source_rows
from tools.release_engineering.stage3_benchmark_readiness import BenchmarkContractError

SOURCE_MANIFEST_DIGEST = "58207315157aecd7a29bec4c41773180d39ec5a115cac6ab9188e437f11c0f75"
OPENML_WHEEL_SHA256 = "1fa91e59b2665130f24fe8adc0fbd074bed53d2f002eec8c3b7d5620e493eb4c"
ARFF_WHEEL_SHA256 = "b728693ab72a387448d5fb2fc1a4f34e6d613cef7822bbb08d791308917b96a7"
AMLB_COMMIT = "73823c55d8674761aab25520a75cbeea065ca124"
AMLB_LOADER_SHA256 = "04228c4074c91389ad0946706380da88c13cbc1684a26894eb7e8e3c0f5cb0de"
AMLB_PATCH_SHA256 = "6afc0acf0042c02cddb5740c9dbc09d130aa5db0514c7b4bb6b2ef8741eff9c9"
TASK_IDS = {168757, 7593, 362423}
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
SCHEMA = "vixana.stage3.b0-loader-attestation/1"
PROBE_SCHEMA = "vixana.stage3.b0-loader-probe/1"
_REQUIRED = {
    "schema", "task_id", "dataset_id", "dataset_version", "target", "source_sha256",
    "official_split_sha256", "source_manifest_digest", "source_digest",
    "correspondence_digest", "python_version", "openml_version", "numpy_version",
    "pandas_version", "arff_version", "amlb_source_commit", "amlb_compat_patch_sha256",
    "openml_import_compatibility", "amlb_import_mode", "amlb_config", "row_count",
    "column_names", "feature_names", "categorical_indicator", "target_declared_domain",
    "loaded_target_categories", "observed_target_labels", "missing_counts",
    "source_to_openml_semantic_rows_sha256", "amlb_fold_zero_semantic_rows_sha256",
    "folds", "openml_loader_status", "amlb_loader_status", "correspondence_status",
    "formal_admission_status", "protected_execution_status", "physical_fit_authority",
    "array_target_encoding", "array_feature_numeric_precision_changes",
    "array_target_numeric_precision_changes", "array_projection_status",
}


def _reject(message: str) -> None:
    raise BenchmarkContractError(message)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _source_semantic_digest(path: Path, attributes: list[dict]) -> tuple[str, int]:
    class Missing:
        @staticmethod
        def isna(value):
            return value is None

    digest = hashlib.sha256()
    count = 0
    for values in _source_rows(path, len(attributes)):
        digest.update(hashlib.sha256(_semantic_row(values, attributes, Missing)).digest())
        count += 1
    return digest.hexdigest(), count


def verify_loader_probe(report: dict, pinned: dict, source_path: Path) -> None:
    """Fail closed against a pinned source and fold correspondence record."""
    if type(report) is not dict or set(report) != _REQUIRED:
        _reject("loader report schema fields changed or authority field added")
    source, correspondence = pinned["source"], pinned["correspondence"]
    task = source["task"]
    if (report["schema"] != PROBE_SCHEMA or report["task_id"] != task["task_id"]
            or report["dataset_id"] != task["dataset_id"]
            or report["dataset_version"] != task["dataset_version"]
            or report["target"] != source["target"]
            or report["source_sha256"] != source["content_sha256"]
            or report["official_split_sha256"] != correspondence["official_split_artifact_sha256"]
            or report["source_manifest_digest"] != SOURCE_MANIFEST_DIGEST
            or report["source_digest"] != pinned["source_digest"]
            or report["correspondence_digest"] != pinned["correspondence_digest"]):
        _reject("loader report source, task, dataset, or split identity mismatch")
    if (report["python_version"] != "3.11.15" or report["openml_version"] != "0.13.1"
            or report["arff_version"] != "2.5.0"
            or report["numpy_version"] != "2.3.5" or report["pandas_version"] != "2.3.3"
            or report["amlb_source_commit"] != AMLB_COMMIT
            or report["amlb_compat_patch_sha256"] != AMLB_PATCH_SHA256
            or report["openml_import_compatibility"] != "numpy-sctypes-startup-table-only"
            or report["amlb_import_mode"] != "loader-module-without-benchmark-package-init"
            or report["amlb_config"] != {"openml.infer_dtypes": False}):
        _reject("loader dependency, source, patch, or configuration mismatch")
    if (report["openml_loader_status"] != "OPENML_LOADER_OBSERVED"
            or report["amlb_loader_status"] != "AMLB_LOADER_OBSERVED"
            or report["correspondence_status"] != "LOADER_CORRESPONDENCE_VERIFIED"
            or report["formal_admission_status"] != "FORMAL_DATASET_ADMISSION_PENDING"
            or report["protected_execution_status"] != "PROTECTED_EXECUTION_NOT_AUTHORIZED"
            or report["physical_fit_authority"] != 0):
        _reject("unsupported loader, admission, or execution claim")
    columns = source["column_ids"]
    target_index = source["target_index"]
    features = [name for i, name in enumerate(columns) if i != target_index]
    categorical = [item["type"] == "nominal" for i, item in enumerate(source["attributes"])
                   if i != target_index]
    declared = source["target_declared_domain"]
    expected_encoding = ({str(i): label for i, label in enumerate(declared)}
                         if declared is not None else None)
    if (type(report["row_count"]) is not int or report["row_count"] != source["row_count"]
            or report["column_names"] != columns or report["feature_names"] != features
            or report["categorical_indicator"] != categorical
            or report["missing_counts"] != source["missing_counts"]
            or report["target_declared_domain"] != declared
            or report["loaded_target_categories"] != declared
            or report["observed_target_labels"] != (sorted(declared) if declared else [])
            or report["array_target_encoding"] != expected_encoding
            or report["array_projection_status"] != "REVERSIBLE_CLASSES_FLOAT32_NUMERIC"):
        _reject("loader row, feature, target, class, missing, or encoding mismatch")
    changes = report["array_feature_numeric_precision_changes"]
    numeric_features = {item["name"] for item in source["attributes"]
                        if item["type"] != "nominal" and item["name"] != source["target"]}
    if (type(changes) is not dict or not set(changes).issubset(numeric_features)
            or any(type(value) is not int or not 0 < value <= source["row_count"]
                   for value in changes.values())
            or type(report["array_target_numeric_precision_changes"]) is not int
            or not 0 <= report["array_target_numeric_precision_changes"] <= source["row_count"]
            or (declared is not None and report["array_target_numeric_precision_changes"] != 0)):
        _reject("unsupported array precision observation")
    if not source_path.is_file() or _sha256(source_path) != source["content_sha256"]:
        _reject("source bytes differ from pinned source")
    semantic_digest, row_count = _source_semantic_digest(source_path, source["attributes"])
    if (row_count != source["row_count"]
            or report["source_to_openml_semantic_rows_sha256"] != semantic_digest
            or type(report["amlb_fold_zero_semantic_rows_sha256"]) is not str
            or HEX64.fullmatch(report["amlb_fold_zero_semantic_rows_sha256"]) is None):
        _reject("source-to-loader row order or AMLB observation digest mismatch")
    expected_folds = correspondence["fold_bindings"]
    if type(report["folds"]) is not list or len(report["folds"]) != len(expected_folds):
        _reject("official fold count mismatch")
    for actual, expected in zip(report["folds"], expected_folds, strict=True):
        if actual != {key: expected[key] for key in (
                "fold", "train_count", "test_count", "train_rows_digest",
                "test_rows_digest", "dataset_to_fold_digest")}:
            _reject("official fold index interpretation or binding mismatch")


def build_loader_attestation(source_manifest_path: Path, reports_root: Path,
                             evidence_root: Path, wheel_root: Path,
                             amlb_source: Path, patch_path: Path,
                             probe_source: Path) -> dict:
    source_manifest = json.loads(source_manifest_path.read_text(encoding="utf-8"))
    payload = {key: value for key, value in source_manifest.items() if key != "digest"}
    if (source_manifest.get("digest") != SOURCE_MANIFEST_DIGEST
            or canonical_digest(payload) != SOURCE_MANIFEST_DIGEST
            or {entry["task_id"] for entry in source_manifest["tasks"]} != TASK_IDS):
        _reject("pinned source-content manifest changed")
    if (_sha256(wheel_root / "openml-0.13.1-py3-none-any.whl") != OPENML_WHEEL_SHA256
            or _sha256(wheel_root / "liac_arff-2.5.0-py3-none-any.whl") != ARFF_WHEEL_SHA256
            or _sha256(amlb_source / "amlb/datasets/openml.py") != AMLB_LOADER_SHA256
            or _sha256(patch_path) != AMLB_PATCH_SHA256):
        _reject("pinned loader wheel, source, or patch bytes changed")
    if (subprocess.check_output(["git", "-C", str(amlb_source), "rev-parse", "HEAD"],
                                text=True).strip() != AMLB_COMMIT
            or subprocess.check_output(["git", "-C", str(amlb_source), "status", "--porcelain"],
                                       text=True).strip()):
        _reject("AMLB source checkout is not the clean pinned commit")
    reports = []
    for pinned in sorted(source_manifest["tasks"], key=lambda entry: entry["task_id"]):
        task_id = pinned["task_id"]
        report = json.loads((reports_root / f"{task_id}-loader-probe.json").read_text())
        verify_loader_probe(report, pinned, evidence_root / f"{task_id}-source.arff")
        reports.append({"task_id": task_id, "probe_digest": canonical_digest(report),
                        "observation": report,
                        "slot_reference_digests": [slot["digest"] for slot in pinned["slot_bindings"]]})
    wheel_entries = [{"filename": path.name, "sha256": _sha256(path)}
                     for path in sorted(wheel_root.glob("*.whl"))]
    result = {
        "schema": SCHEMA, "source_content_manifest_digest": SOURCE_MANIFEST_DIGEST,
        "probe_source_sha256": _sha256(probe_source),
        "openml_wheel_sha256": OPENML_WHEEL_SHA256,
        "liac_arff_wheel_sha256": ARFF_WHEEL_SHA256,
        "amlb_source_commit": AMLB_COMMIT, "amlb_loader_source_sha256": AMLB_LOADER_SHA256,
        "amlb_compat_patch_sha256": AMLB_PATCH_SHA256,
        "wheel_inputs": wheel_entries,
        "sandbox": {"method": "bubblewrap-unprivileged", "network": "unshared",
                    "host_credentials": "not-mounted", "datasets": "read-only-bind",
                    "writes": "disposable-work-and-tmp-only", "address_space_bytes": 4_000_000_000,
                    "cpu_seconds": 600, "wall_seconds": 900, "open_files": 128},
        "tasks": reports,
        "source_status": "SOURCE_CONTENT_VERIFIED",
        "openml_loader_status": "OPENML_LOADER_OBSERVED",
        "amlb_loader_status": "AMLB_LOADER_OBSERVED",
        "correspondence_status": "LOADER_CORRESPONDENCE_VERIFIED",
        "amlb_feature_metadata_status": "NOT_OBSERVED_OFFICIAL_FEATURE_METADATA_ABSENT",
        "formal_admission_status": "FORMAL_DATASET_ADMISSION_PENDING",
        "protected_execution_status": "PROTECTED_EXECUTION_NOT_AUTHORIZED",
        "scientific_execution": "NOT_PERFORMED", "physical_fit_authority": 0,
    }
    return {**result, "digest": canonical_digest(result)}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-manifest", type=Path, required=True)
    parser.add_argument("--reports-root", type=Path, required=True)
    parser.add_argument("--evidence-root", type=Path, required=True)
    parser.add_argument("--wheel-root", type=Path, required=True)
    parser.add_argument("--amlb-source", type=Path, required=True)
    parser.add_argument("--patch", type=Path, required=True)
    parser.add_argument("--probe-source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = build_loader_attestation(args.source_manifest, args.reports_root,
                                      args.evidence_root, args.wheel_root,
                                      args.amlb_source, args.patch, args.probe_source)
    args.output.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n",
                           encoding="utf-8")
    print(result["digest"])
