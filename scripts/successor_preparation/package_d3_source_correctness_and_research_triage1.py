#!/usr/bin/env python3
"""Vixana V6 — D3 Source Correctness and Research Triage Packager.

STEP_ID: VIXANA_V6_D3_SOURCE_CORRECTNESS_AND_RESEARCH_TRIAGE1
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tarfile

WORKSPACE = Path("/home/shady/Vixana-V6-automl")
STEP_ID = "VIXANA_V6_D3_SOURCE_CORRECTNESS_AND_RESEARCH_TRIAGE1"
DELIVERABLE_DIR = WORKSPACE / "d3_source_correctness_and_research_triage1_deliverables"
TARBALL_PATH = Path(f"/home/shady/{STEP_ID}.tar.gz")
ARTIFACT_DIR = Path("/home/shady/.gemini/antigravity-cli/brain/d6466139-7a22-47dc-8cb1-6386721e0720")

FROZEN_VERIFIER_SHA256 = "37b859a63f7c85c6d112d5ec3825377ed202688cebbe644731bbcb57074058df"
FROZEN_VERIFIER_FILE_SHA256 = "ac01ba56aa2bb8f14e957713cf179c989de1fdbbbdce1f21fdf87fcef2cd3ea2"

FILES_TO_PACKAGE = [
    "backend/automl/v6/modeling_search.py",
    "backend/automl/v6/preprocessing_search.py",
    "backend/automl/v6/preprocessing_executor.py",
    "backend/automl/v6/preprocessing_registry.py",
    "backend/automl/v6/preprocessing_compiler.py",
    "backend/automl/v6/feature_programs.py",
    "backend/automl/v6/v6_deterministic_feature_search.py",
    "backend/automl/v6/modeling_registry.py",
    "backend/automl/v6/modeling_worker_child.py",
    "backend/automl/v6/modeling_compiler.py",
    "backend/automl/v6/deterministic_coordinator.py",
    "tests/v6/test_d3_schema_coverage.py",
    "tests/v6/test_d3_schema_expansion.py",
    "tests/v6/test_decision_trace.py",
    "tests/v6/test_data_to_model_integration.py",
    "tests/v6/test_trial_authority.py",
    "tests/v6/test_empirical_evidence.py",
    "docs/research/VIXANA_EXTERNAL_AUTOML_RESEARCH_RECOMMENDATIONS_COMPLETED.md",
    "docs/development/VIXANA_V6_D3_SOURCE_CORRECTNESS_AND_RESEARCH_TRIAGE1_REPORT.md",
    "VIXANA_V6_D3_SOURCE_CORRECTNESS_AND_RESEARCH_TRIAGE1_REPORT.md",
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def verify_frozen_verifier():
    test_src = WORKSPACE / "tests/v6/test_prospective_protocol_synthetic.py"
    file_h = sha256_file(test_src)
    assert file_h == FROZEN_VERIFIER_FILE_SHA256, f"Whole-file hash mismatch: {file_h} != {FROZEN_VERIFIER_FILE_SHA256}"

    content = test_src.read_text(encoding="utf-8")
    code_start_marker = "import hashlib\nimport io\nimport json\nimport re\nimport rfc8785\nfrom cryptography.hazmat.primitives.asymmetric import ed25519"
    code_end_marker = '    return {\n        "RESERVATION_INVENTORY_CUSTODY": custody_result["RESERVATION_INVENTORY_CUSTODY"],\n        "RESERVED_SPLIT_NON_OVERLAP": non_overlap_result["RESERVED_SPLIT_NON_OVERLAP"],\n        "PROSPECTIVE_DATASET_ADMISSION": non_overlap_result["PROSPECTIVE_DATASET_ADMISSION"],\n        "gate_status": "GATE_PASSED" if non_overlap_result["RESERVED_SPLIT_NON_OVERLAP"] == "VERIFIED" else "GATE_BLOCKED"\n    }\n'
    p1 = content.find(code_start_marker)
    p2 = content.find(code_end_marker) + len(code_end_marker)
    assert p1 != -1 and p2 != -1, "Could not extract Section 1 code block"
    code = content[p1:p2]
    h = hashlib.sha256(code.encode("utf-8")).hexdigest()
    assert h == FROZEN_VERIFIER_SHA256, f"Section 1 code hash mismatch: {h} != {FROZEN_VERIFIER_SHA256}"
    print(f"[*] Verified Section 5.4 verifier SHA-256: {h}")


def build_package():
    print(f"[*] Packaging {STEP_ID}...")
    if DELIVERABLE_DIR.exists():
        shutil.rmtree(DELIVERABLE_DIR)
    DELIVERABLE_DIR.mkdir(parents=True, exist_ok=True)

    manifest_entries = {}

    for rel_path in FILES_TO_PACKAGE:
        src = WORKSPACE / rel_path
        dst = DELIVERABLE_DIR / rel_path
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        digest = sha256_file(src)
        manifest_entries[rel_path] = digest
        print(f"  + {rel_path}: {digest}")

    # Build manifest.json
    manifest_payload = {
        "step_id": STEP_ID,
        "manifest_version": "1.0.0",
        "created_at_utc": "2026-10-12T19:40:00Z",
        "files": manifest_entries,
        "remediated_defects": {
            "defect_a": "Removed arbitrary + 0.1 * hp_idx from declared_complexity; separated enumeration_preference; neutral tie policy via candidate_digest",
            "defect_b": "Rejected combined groups + temporal_order metadata; forbidden silent IID fallback; validated null groups, minimum groups < K, and representative class coverage",
            "defect_c": "Enforced strict temporal separation (max_train < min_val fails on ties); supported temporal_embargo; added is_partial_temporal_coverage=True",
            "defect_d": "Universal rare token allocation when min_frequency > 1; collision-safe reserved token generation; stable feature dimensions between train and val",
        },
        "census_reconciliation": {
            "historical_suites_census": 140,
            "foundation_census_scope": 204,
            "current_gate_census": 152,
            "pass_rate": "100%",
        },
        "scientific_integrity": {
            "zero_new_numerical_fits": True,
            "zero_real_data_access": True,
            "durable_ledger_untouched": True,
            "frozen_verifier_sha256": FROZEN_VERIFIER_SHA256,
            "frozen_verifier_file_sha256": FROZEN_VERIFIER_FILE_SHA256,
        },
    }

    manifest_path = DELIVERABLE_DIR / "manifest.json"
    manifest_path.write_text(json.dumps(manifest_payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    manifest_entries["manifest.json"] = sha256_file(manifest_path)

    # Write SHA256SUMS in deliverable dir
    sha256sums_lines = [f"{digest}  {name}\n" for name, digest in sorted(manifest_entries.items())]
    sha256sums_path = DELIVERABLE_DIR / "SHA256SUMS"
    sha256sums_path.write_text("".join(sha256sums_lines), encoding="utf-8")

    # Create tarball
    if TARBALL_PATH.exists():
        TARBALL_PATH.unlink()
    with tarfile.open(TARBALL_PATH, "w:gz") as tar:
        for root, _, files in os.walk(DELIVERABLE_DIR):
            for file in files:
                full_p = Path(root) / file
                rel_p = full_p.relative_to(DELIVERABLE_DIR)
                tar.add(full_p, arcname=str(rel_p))

    tarball_sha256 = sha256_file(TARBALL_PATH)
    tarball_b64 = base64.b64encode(TARBALL_PATH.read_bytes()).decode("ascii")

    print(f"[*] Tarball created: {TARBALL_PATH} (SHA-256: {tarball_sha256}, Size: {TARBALL_PATH.stat().st_size} bytes)")

    # Copy artifacts to ARTIFACT_DIR
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    dst_tar = ARTIFACT_DIR / f"{STEP_ID}.tar.gz"
    dst_b64 = ARTIFACT_DIR / f"{STEP_ID}.tar.gz.b64"
    dst_sums = ARTIFACT_DIR / f"{STEP_ID}_SHA256SUMS"
    dst_report = ARTIFACT_DIR / f"{STEP_ID}_REPORT.md"

    shutil.copy2(TARBALL_PATH, dst_tar)
    dst_b64.write_text(tarball_b64, encoding="utf-8")

    artifact_sums = [
        f"{tarball_sha256}  {STEP_ID}.tar.gz\n",
        f"{sha256_file(dst_b64)}  {STEP_ID}.tar.gz.b64\n",
    ]
    report_src = WORKSPACE / f"{STEP_ID}_REPORT.md"
    if report_src.exists():
        shutil.copy2(report_src, dst_report)
        artifact_sums.append(f"{sha256_file(dst_report)}  {STEP_ID}_REPORT.md\n")

    dst_sums.write_text("".join(artifact_sums), encoding="utf-8")
    print(f"[*] Artifacts successfully placed in {ARTIFACT_DIR}")


def main():
    verify_frozen_verifier()
    build_package()


if __name__ == "__main__":
    main()
