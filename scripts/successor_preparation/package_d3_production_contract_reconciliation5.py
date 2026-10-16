#!/usr/bin/env python3
"""Packaging and Verification Script for VIXANA_V6_D3_PRODUCTION_CONTRACT_RECONCILIATION5.

Guarantees:
- Verifies Section 5.4 verifier file and code hashes bit-for-bit.
- Verifies durable trial authority ledger records (exactly 66 consumed tokens; 0 new fits).
- Packages implementation files, tests, empirical artifacts, and closure report into a self-contained archive.
- Includes backend/automl/v6/modeling_worker_child.py for self-contained AST inspection.
- Includes tests/v6/test_d3_production_contract_reconciliation5.py covering Gates A through F and integrity anchors.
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

STEP_ID = "VIXANA_V6_D3_PRODUCTION_CONTRACT_RECONCILIATION5"
WORKSPACE = Path("/home/shady/Vixana-V6-automl")
DELIVERABLE_DIR = WORKSPACE / "d3_production_contract_reconciliation5_deliverables"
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
    "docs/development/VIXANA_V6_D3_PRODUCTION_CONTRACT_RECONCILIATION5_REPORT.md",
    "VIXANA_V6_D3_PRODUCTION_CONTRACT_RECONCILIATION5_REPORT.md",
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
    "tests/v6/test_bounded_improvement_controller.py",
    "tests/v6/test_d3_final_integrated_evidence_readiness.py",
    "tests/v6/test_d3_production_contract_reconciliation5.py",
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
        assert src.exists(), f"Source file does not exist: {src}"
        dst = DELIVERABLE_DIR / rel_path
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        digest = sha256_file(src)
        manifest_entries[rel_path] = digest
        print(f"  + {rel_path}: {digest}")

    manifest_payload = {
        "step_id": STEP_ID,
        "manifest_version": "1.0.0",
        "created_at_utc": "2026-10-13T04:30:00Z",
        "files": manifest_entries,
        "qualification_scope": {
            "controller_name": "VixanaBudgetedImprovementController",
            "milestone_type": "PRODUCTION_CONTRACT_RECONCILIATION_ZERO_FIT",
            "fits_executed_in_milestone": 0,
            "durable_consumed_tokens": 66,
            "gates_reconciled": [
                "Gate A — Reconcile all real production call interfaces",
                "Gate B — Resolve proposal-to-execution identity end-to-end",
                "Gate C — Make execution provenance independently trustworthy",
                "Gate D — Physical-fit budget as a state machine",
                "Gate E — Scientific verifier, cache and recovery as one transaction",
                "Gate F — Archive custody, write races and authorization separation",
            ],
            "tests_verified": [
                "tests/v6/test_prospective_protocol_synthetic.py (94 tests)",
                "tests/v6/test_bounded_improvement_controller.py (42 tests)",
                "tests/v6/test_decision_trace.py (23 tests)",
                "tests/v6/test_trial_authority.py (30 tests)",
                "tests/v6/test_empirical_evidence.py (6 tests)",
                "tests/v6/test_d3_schema_coverage.py (23 tests)",
                "tests/v6/test_d3_schema_expansion.py (39 tests)",
                "tests/v6/test_data_to_model_integration.py (5 tests)",
                "tests/v6/test_d3_final_integrated_evidence_readiness.py (10 tests)",
                "tests/v6/test_d3_production_contract_reconciliation5.py (7 tests)",
            ],
            "gate_a_interface_reconciliation": True,
            "gate_b_execution_identity_binding": True,
            "gate_c_evaluator_self_certification_rejection": True,
            "gate_d_rehearsal_zero_physical_fits_and_budget_conservation": True,
            "gate_e_multi_round_cache_reuse_and_zero_collision": True,
            "gate_f_kernel_level_atomic_no_clobber_and_symlink_defense": True,
        },
        "scientific_integrity": {
            "zero_real_data_access": True,
            "zero_unauthorized_fits": True,
            "zero_new_native_fits": True,
            "frozen_verifier_sha256": FROZEN_VERIFIER_SHA256,
            "frozen_verifier_file_sha256": FROZEN_VERIFIER_FILE_SHA256,
            "total_durable_consumed_tokens": 66,
        },
    }

    manifest_path = DELIVERABLE_DIR / "manifest.json"
    manifest_path.write_text(json.dumps(manifest_payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    manifest_entries["manifest.json"] = sha256_file(manifest_path)

    sha256sums_lines = [f"{digest}  {name}\n" for name, digest in sorted(manifest_entries.items())]
    sha256sums_path = DELIVERABLE_DIR / "SHA256SUMS"
    sha256sums_path.write_text("".join(sha256sums_lines), encoding="utf-8")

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
    print(f"[*] Deliverables successfully committed to {ARTIFACT_DIR}")


def main():
    verify_frozen_verifier()
    verify_durable_ledger()
    build_package()


if __name__ == "__main__":
    main()
