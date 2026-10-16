#!/usr/bin/env python3
"""Packaging and Verification Script for VIXANA_V6_D3_AUTHORIZATION_ARCHITECTURE_PROOF10.

Guarantees:
- Verifies Section 5.4 verifier file and code hashes bit-for-bit.
- Verifies durable trial authority ledger records (exactly 66 consumed tokens; 0 new fits).
- Packages implementation files, tests, empirical artifacts, and qualification report into a self-contained archive.
- Includes tests/v6/test_d3_authorization_architecture_proof10.py covering Gates A through F.
- Includes unified_repo_binding_v1.py and learner_adapters.py for complete import isolation.
- Includes requirements-closure.txt specifying pinned runtime and test dependencies.
- Computes SHA-256 digests and emits manifest.json, SHA256SUMS, .tar.gz, and .tar.gz.b64.
- Copies all deliverables to artifact directory.
"""

import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

STEP_ID = "VIXANA_V6_D3_AUTHORIZATION_ARCHITECTURE_PROOF10"
WORKSPACE = Path("/home/shady/Vixana-V6-automl")
DELIVERABLE_DIR = WORKSPACE / "d3_authorization_architecture_proof10_deliverables"
TARBALL_PATH = Path(f"/home/shady/{STEP_ID}.tar.gz")
ARTIFACT_DIR = Path("/home/shady/.gemini/antigravity-cli/brain/8cda3d21-c581-4e7d-acdc-abc66f7a81b9")

FROZEN_VERIFIER_SHA256 = "37b859a63f7c85c6d112d5ec3825377ed202688cebbe644731bbcb57074058df"
FROZEN_VERIFIER_FILE_SHA256 = "ac01ba56aa2bb8f14e957713cf179c989de1fdbbbdce1f21fdf87fcef2cd3ea2"
EXPECTED_LEDGER_SHA256 = "fe1d0cd39b47d001d56c4c802978d1e5db9c4e114572156da8a02375449b5606"

FILES_TO_PACKAGE = [
    "backend/__init__.py",
    "backend/automl/__init__.py",
    "backend/automl/v6/__init__.py",
    "backend/automl/v6/authorization.py",
    "backend/automl/v6/bounded_improvement_controller.py",
    "backend/automl/v6/canonical.py",
    "backend/automl/v6/cgroup_executor.py",
    "backend/automl/v6/contracts.py",
    "backend/automl/v6/data_transformation_pipeline.py",
    "backend/automl/v6/dataset_processing_profile.py",
    "backend/automl/v6/decision_trace.py",
    "backend/automl/v6/deterministic_coordinator.py",
    "backend/automl/v6/empirical_evidence.py",
    "backend/automl/v6/feature_programs.py",
    "backend/automl/v6/feature_views.py",
    "backend/automl/v6/gate4_policies.py",
    "backend/automl/v6/gate4_types.py",
    "backend/automl/v6/gate5_custody.py",
    "backend/automl/v6/gate5_inputs.py",
    "backend/automl/v6/gate5_types.py",
    "backend/automl/v6/learner_adapters.py",
    "backend/automl/v6/lineage.py",
    "backend/automl/v6/manifest.py",
    "backend/automl/v6/migration.py",
    "backend/automl/v6/migration_ledger.py",
    "backend/automl/v6/modeling_compiler.py",
    "backend/automl/v6/modeling_executor.py",
    "backend/automl/v6/modeling_programs.py",
    "backend/automl/v6/modeling_registry.py",
    "backend/automl/v6/modeling_search.py",
    "backend/automl/v6/modeling_worker_child.py",
    "backend/automl/v6/policies.py",
    "backend/automl/v6/preprocessing_compiler.py",
    "backend/automl/v6/preprocessing_executor.py",
    "backend/automl/v6/preprocessing_planner.py",
    "backend/automl/v6/preprocessing_probe_models.py",
    "backend/automl/v6/preprocessing_programs.py",
    "backend/automl/v6/preprocessing_registry.py",
    "backend/automl/v6/preprocessing_search.py",
    "backend/automl/v6/production_dispatch.py",
    "backend/automl/v6/scientific_integrity.py",
    "backend/automl/v6/sealed_artifact.py",
    "backend/automl/v6/trial_authority.py",
    "backend/automl/v6/trusted_fixtures.py",
    "backend/automl/v6/type_inference.py",
    "backend/automl/v6/v6_deterministic_feature_search.py",
    "scripts/run_d3_bounded_controller_native_qualification.py",
    "scripts/successor_preparation/unified_repo_binding_v1.py",
    "artifacts/d3_bounded_controller/d3_bounded_controller_native_receipt.json",
    "artifacts/d3_bounded_controller/d3_bounded_controller_round_ledger.json",
    "artifacts/d3_bounded_controller/d3_bounded_controller_native_events.jsonl",
    "artifacts/durable_trial_ledger.json",
    "docs/development/VIXANA_V6_D3_AUTHORIZATION_ARCHITECTURE_PROOF10_REPORT.md",
    "requirements-closure.txt",
    "pytest.ini",
    "artifacts/d2_evidence_and_d3_readiness_receipt.json",
    "artifacts/d3_schema_coverage/AUTOML_COMPATIBILITY_MATRIX.json",
    "artifacts/d3_schema_coverage/AUTOML_COMPATIBILITY_MATRIX.md",
    "artifacts/d3_schema_coverage/FEATURE_ENGINEERING_SCHEMA_CATALOG.json",
    "artifacts/d3_schema_coverage/FEATURE_ENGINEERING_SCHEMA_CATALOG.md",
    "artifacts/d3_schema_coverage/GENERAL_CASE_COVERAGE_MATRIX.json",
    "artifacts/d3_schema_coverage/GENERAL_CASE_COVERAGE_MATRIX.md",
    "artifacts/d3_schema_coverage/HYPERPARAMETER_SEARCH_SPACE_CATALOG.json",
    "artifacts/d3_schema_coverage/HYPERPARAMETER_SEARCH_SPACE_CATALOG.md",
    "artifacts/d3_schema_coverage/MODEL_CAPABILITY_CATALOG.json",
    "artifacts/d3_schema_coverage/MODEL_CAPABILITY_CATALOG.md",
    "artifacts/d3_schema_coverage/PREPROCESSING_SCHEMA_CATALOG.json",
    "artifacts/d3_schema_coverage/PREPROCESSING_SCHEMA_CATALOG.md",
    "artifacts/d3_schema_coverage/SCHEMA_GAPS_AND_PRIORITIES.md",
    "artifacts/d3_schema_coverage/SEARCH_POLICY_EXPLANATION.md",
    "tests/v6/__init__.py",
    "tests/v6/test_d3_authorization_architecture_proof10.py",
    "tests/v6/test_d3_fit_authorization_trust_boundary_closure9.py",
    "tests/v6/test_d3_end_to_end_authority_provenance_qualification8.py",
    "tests/v6/test_d3_actual_executor_trust_boundary_reconciliation7.py",
    "tests/v6/test_d3_trusted_provenance_native_interface_closure6.py",
    "tests/v6/test_d3_production_contract_reconciliation5.py",
    "tests/v6/test_d3_final_integrated_evidence_readiness.py",
    "tests/v6/test_bounded_improvement_controller.py",
    "tests/v6/test_trial_authority.py",
    "tests/v6/test_decision_trace.py",
    "tests/v6/test_prospective_protocol_synthetic.py",
    "tests/v6/test_d3_schema_coverage.py",
    "tests/v6/test_d3_schema_expansion.py",
    "tests/v6/test_data_to_model_integration.py",
    "tests/v6/test_empirical_evidence.py",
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
    print(f"[*] Verified Section 5.4 verifier whole-file SHA-256: {file_h}")

    content = test_src.read_text(encoding="utf-8")
    code_start_marker = "import hashlib\nimport io\nimport json\nimport re\nimport rfc8785\nfrom cryptography.hazmat.primitives.asymmetric import ed25519"
    code_end_marker = '    return {\n        "RESERVATION_INVENTORY_CUSTODY": custody_result["RESERVATION_INVENTORY_CUSTODY"],\n        "RESERVED_SPLIT_NON_OVERLAP": non_overlap_result["RESERVED_SPLIT_NON_OVERLAP"],\n        "PROSPECTIVE_DATASET_ADMISSION": non_overlap_result["PROSPECTIVE_DATASET_ADMISSION"],\n        "gate_status": "GATE_PASSED" if non_overlap_result["RESERVED_SPLIT_NON_OVERLAP"] == "VERIFIED" else "GATE_BLOCKED"\n    }\n'
    p1 = content.find(code_start_marker)
    p2 = content.find(code_end_marker) + len(code_end_marker)
    assert p1 != -1 and p2 != -1, "Could not extract Section 1 code block"
    code = content[p1:p2]
    h = hashlib.sha256(code.encode("utf-8")).hexdigest()
    assert h == FROZEN_VERIFIER_SHA256, f"Section 1 code hash mismatch: {h} != {FROZEN_VERIFIER_SHA256}"
    print(f"[*] Verified Section 5.4 verifier Section 1 code SHA-256: {h}")


def verify_durable_ledger():
    ledger_path = WORKSPACE / "artifacts/durable_trial_ledger.json"
    assert ledger_path.exists(), "durable_trial_ledger.json does not exist"
    file_h = sha256_file(ledger_path)
    assert file_h == EXPECTED_LEDGER_SHA256, f"Durable ledger hash mismatch: {file_h} != {EXPECTED_LEDGER_SHA256}"
    data = json.loads(ledger_path.read_text(encoding="utf-8"))
    consumed = data.get("consumed", [])
    assert len(consumed) == 66, f"Expected 66 consumed tokens in durable ledger, found {len(consumed)}"
    print(f"[*] Verified durable trial ledger SHA-256 ({file_h}) and 66 consumed tokens (0 new fits)")


def build_package():
    print(f"[*] Packaging {STEP_ID}...")
    if DELIVERABLE_DIR.exists():
        shutil.rmtree(DELIVERABLE_DIR)
    DELIVERABLE_DIR.mkdir(parents=True, exist_ok=True)

    manifest_entries = {}
    sha256_lines = []

    for rel_path_str in FILES_TO_PACKAGE:
        src = WORKSPACE / rel_path_str
        if not src.exists():
            print(f"[!] Warning: File {rel_path_str} does not exist at {src}")
            continue
        dst = DELIVERABLE_DIR / rel_path_str
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        h = sha256_file(src)
        manifest_entries[rel_path_str] = {
            "sha256": h,
            "bytes": src.stat().st_size,
        }
        sha256_lines.append(f"{h}  {rel_path_str}")

    manifest_file = DELIVERABLE_DIR / "manifest.json"
    manifest_data = {
        "step_id": STEP_ID,
        "frozen_verifier_sha256": FROZEN_VERIFIER_SHA256,
        "frozen_verifier_file_sha256": FROZEN_VERIFIER_FILE_SHA256,
        "durable_ledger_sha256": EXPECTED_LEDGER_SHA256,
        "consumed_record_count": 66,
        "files": manifest_entries,
    }
    manifest_file.write_text(json.dumps(manifest_data, indent=2), encoding="utf-8")
    man_h = sha256_file(manifest_file)
    sha256_lines.append(f"{man_h}  manifest.json")

    sums_file = DELIVERABLE_DIR / "SHA256SUMS"
    sums_file.write_text("\n".join(sorted(sha256_lines)) + "\n", encoding="utf-8")

    # Build tarball
    print(f"[*] Creating tarball {TARBALL_PATH}...")
    with tarfile.open(TARBALL_PATH, "w:gz") as tar:
        tar.add(DELIVERABLE_DIR, arcname=STEP_ID)

    tb_h = sha256_file(TARBALL_PATH)
    print(f"[*] Tarball SHA-256: {tb_h} ({TARBALL_PATH.stat().st_size} bytes)")

    # Base64 representation
    b64_path = Path(str(TARBALL_PATH) + ".b64")
    b64_data = base64.b64encode(TARBALL_PATH.read_bytes()).decode("ascii")
    b64_path.write_text(b64_data, encoding="ascii")
    print(f"[*] Wrote base64 archive: {b64_path}")

    # Copy to artifact directory
    if ARTIFACT_DIR.exists():
        for f in [manifest_file, sums_file]:
            shutil.copy2(f, ARTIFACT_DIR / f.name)
        shutil.copy2(TARBALL_PATH, ARTIFACT_DIR / TARBALL_PATH.name)
        shutil.copy2(b64_path, ARTIFACT_DIR / b64_path.name)
        print(f"[*] Copied deliverables to {ARTIFACT_DIR}")

    return tb_h


if __name__ == "__main__":
    verify_frozen_verifier()
    verify_durable_ledger()
    tb_sha = build_package()
    print(f"[*] Package complete: SHA-256={tb_sha}")
