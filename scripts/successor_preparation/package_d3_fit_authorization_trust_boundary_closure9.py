#!/usr/bin/env python3
"""Packaging and Verification Script for VIXANA_V6_D3_FIT_AUTHORIZATION_TRUST_BOUNDARY_CLOSURE9.

Guarantees:
- Verifies Section 5.4 verifier file and code hashes bit-for-bit.
- Verifies durable trial authority ledger records (exactly 66 consumed tokens; 0 new fits).
- Packages implementation files, tests, empirical artifacts, and qualification report into a self-contained archive.
- Includes tests/v6/test_d3_fit_authorization_trust_boundary_closure9.py covering Q8-B1 through Q8-B5.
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
import sys
import tarfile

STEP_ID = "VIXANA_V6_D3_FIT_AUTHORIZATION_TRUST_BOUNDARY_CLOSURE9"
WORKSPACE = Path("/home/shady/Vixana-V6-automl")
DELIVERABLE_DIR = WORKSPACE / "d3_fit_authorization_trust_boundary_closure9_deliverables"
TARBALL_PATH = Path(f"/home/shady/{STEP_ID}.tar.gz")
ARTIFACT_DIR = Path("/home/shady/.gemini/antigravity-cli/brain/d6466139-7a22-47dc-8cb1-6386721e0720")

FROZEN_VERIFIER_SHA256 = "37b859a63f7c85c6d112d5ec3825377ed202688cebbe644731bbcb57074058df"
FROZEN_VERIFIER_FILE_SHA256 = "ac01ba56aa2bb8f14e957713cf179c989de1fdbbbdce1f21fdf87fcef2cd3ea2"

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
    "artifacts/d3_bounded_controller/d3_bounded_controller_native_receipt.json",
    "artifacts/d3_bounded_controller/d3_bounded_controller_round_ledger.json",
    "artifacts/d3_bounded_controller/d3_bounded_controller_native_events.jsonl",
    "artifacts/durable_trial_ledger.json",
    "docs/development/VIXANA_V6_D3_FIT_AUTHORIZATION_TRUST_BOUNDARY_CLOSURE9_REPORT.md",
    "VIXANA_V6_D3_FIT_AUTHORIZATION_TRUST_BOUNDARY_CLOSURE9_REPORT.md",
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
    data = json.loads(ledger_path.read_text(encoding="utf-8"))
    consumed = data.get("consumed", [])
    assert len(consumed) == 66, f"Expected 66 consumed tokens in durable ledger, found {len(consumed)}"
    print(f"[*] Verified durable trial ledger: 66 total consumed tokens (zero new fits for {STEP_ID})")


def build_package():
    print(f"[*] Packaging {STEP_ID}...")
    if DELIVERABLE_DIR.exists():
        shutil.rmtree(DELIVERABLE_DIR)
    DELIVERABLE_DIR.mkdir(parents=True, exist_ok=True)

    manifest_entries = {}

    for rel_path in FILES_TO_PACKAGE:
        src = WORKSPACE / rel_path
        if not src.exists():
            print(f"[-] ERROR: Required file missing: {rel_path}", file=sys.stderr)
            sys.exit(1)
        digest = sha256_file(src)
        manifest_entries[rel_path] = {
            "size_bytes": src.stat().st_size,
            "sha256": digest,
        }

    # Write manifest.json
    manifest_data = {
        "step_id": STEP_ID,
        "science_disposition": "Q9_FIT_AUTHORIZATION_TRUST_BOUNDARY_QUALIFIED__NONFITTING_VERIFIED",
        "description": "Single-root-cause fit authorization trust boundary closure: fail-before-spawn boundary, isolated master key custody via SupervisorChannelFactory, restricted evaluator authority view, prohibition of standalone direct worker fitting, elimination of caller-supplied fit grants, dual-digest commitment alignment, lifecycle budget conservation, and frozen Section 5.4 whole-file integrity.",
        "authoritative_invariants": {
            "durable_ledger_consumed_count": 66,
            "durable_ledger_sha256": sha256_file(WORKSPACE / "artifacts/durable_trial_ledger.json"),
            "section_5_4_verifier_sha256": FROZEN_VERIFIER_SHA256,
            "section_5_4_verifier_file_sha256": FROZEN_VERIFIER_FILE_SHA256,
            "authorized_step_ids_for_physical_fit": [],
            "new_physical_fits_spent": 0,
            "new_real_tokens_consumed": 0,
        },
        "files": manifest_entries,
    }

    manifest_path = DELIVERABLE_DIR / "manifest.json"
    manifest_path.write_text(json.dumps(manifest_data, indent=2), encoding="utf-8")
    print(f"[*] Written manifest.json ({len(manifest_entries)} entries)")

    # Write SHA256SUMS
    sums_lines = []
    for rel_path, info in sorted(manifest_entries.items()):
        sums_lines.append(f"{info['sha256']}  {rel_path}")
    sums_lines.append(f"{sha256_file(manifest_path)}  manifest.json")

    sums_path = DELIVERABLE_DIR / "SHA256SUMS"
    sums_path.write_text("\n".join(sums_lines) + "\n", encoding="utf-8")
    print(f"[*] Written SHA256SUMS ({len(sums_lines)} entries)")

    # Build tar.gz
    if TARBALL_PATH.exists():
        TARBALL_PATH.unlink()

    with tarfile.open(TARBALL_PATH, "w:gz") as tar:
        for rel_path in FILES_TO_PACKAGE:
            src = WORKSPACE / rel_path
            tar.add(src, arcname=rel_path)
        tar.add(manifest_path, arcname="manifest.json")
        tar.add(sums_path, arcname="SHA256SUMS")

    tarball_hash = sha256_file(TARBALL_PATH)
    tarball_size = TARBALL_PATH.stat().st_size
    print(f"[*] Created tarball: {TARBALL_PATH} ({tarball_size} bytes, sha256: {tarball_hash})")

    # Build base64-encoded tarball
    b64_path = Path(f"/home/shady/{STEP_ID}.tar.gz.b64")
    b64_bytes = base64.b64encode(TARBALL_PATH.read_bytes())
    b64_path.write_bytes(b64_bytes)
    print(f"[*] Created base64 archive: {b64_path} ({len(b64_bytes)} bytes)")

    # Copy deliverables to artifact directory
    if ARTIFACT_DIR.exists():
        shutil.copy2(TARBALL_PATH, ARTIFACT_DIR / TARBALL_PATH.name)
        shutil.copy2(b64_path, ARTIFACT_DIR / b64_path.name)
        shutil.copy2(sums_path, ARTIFACT_DIR / f"{STEP_ID}_SHA256SUMS")
        print(f"[*] Mirrored deliverables to artifact directory: {ARTIFACT_DIR}")

    # Emit final verification summary
    print("\n" + "=" * 80)
    print(f"PACKAGE BUILD COMPLETE: {STEP_ID}")
    print(f"Tarball Path:    {TARBALL_PATH}")
    print(f"Tarball Size:    {tarball_size} bytes")
    print(f"Tarball SHA-256: {tarball_hash}")
    print(f"B64 Path:        {b64_path}")
    print("=" * 80)


def main():
    verify_frozen_verifier()
    verify_durable_ledger()
    build_package()


if __name__ == "__main__":
    main()
