#!/usr/bin/env python3
"""Vixana V6 — D1 Empirical Cross-Validation and Deterministic Model Selection Deliverables Packager.

STEP_ID: VIXANA_V6_D1_EMPIRICAL_CV_AND_SELECTION1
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
STEP_ID = "VIXANA_V6_D1_EMPIRICAL_CV_AND_SELECTION1"
DELIVERABLE_DIR = WORKSPACE / "d1_empirical_cv_and_selection1_deliverables"
TARBALL_PATH = Path(f"/home/shady/{STEP_ID}.tar.gz")
ARTIFACT_DIR = Path("/home/shady/.gemini/antigravity-cli/brain/d6466139-7a22-47dc-8cb1-6386721e0720")

FROZEN_VERIFIER_SHA256 = "37b859a63f7c85c6d112d5ec3825377ed202688cebbe644731bbcb57074058df"
FROZEN_VERIFIER_FILE_SHA256 = "ac01ba56aa2bb8f14e957713cf179c989de1fdbbbdce1f21fdf87fcef2cd3ea2"

FILES_TO_PACKAGE = [
    "backend/automl/v6/trial_authority.py",
    "backend/automl/v6/deterministic_coordinator.py",
    "backend/automl/v6/modeling_worker_child.py",
    "backend/automl/v6/cgroup_executor.py",
    "backend/automl/v6/v6_deterministic_feature_search.py",
    "scripts/run_d1_empirical_cv_and_selection.py",
    "artifacts/d1_empirical_cv_receipt.json",
    "artifacts/test_trial_authority_transcript.txt",
    "artifacts/test_deterministic_coordinator_transcript.txt",
    "tests/v6/test_trial_authority.py",
    "tests/v6/test_deterministic_coordinator.py",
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

    # Read receipt
    receipt_path = WORKSPACE / "artifacts/d1_empirical_cv_receipt.json"
    with open(receipt_path, "r", encoding="utf-8") as f:
        receipt = json.load(f)

    # Write report inside package
    report_content = f"""# Vixana V6 — D1 Empirical Cross-Validation and Deterministic Model Selection Report

**STEP_ID:** `{STEP_ID}`  
**STOP_MARKER:** `VIXANA_V6_D1_EMPIRICAL_CV_AND_SELECTION1_READY_FOR_INDEPENDENT_SCIENCE_REVIEW`  
**DATE:** 2026-10-12  

---

## 1. Executive Summary

- **Strategy Priority:** Deterministic AutoML first → Optimization & benchmarking → Modeling LLM second → Data Processing LLM third.
- **Milestone Achieved:** First empirical fold-local cross-validation and deterministic model selection across multiple candidate models on true development folds under strict native systemd cgroup v2 containment.
- **Evaluated Candidates:**
  1. `logistic_regression` (digest: `{receipt['candidates_evaluated'][0]['candidate_digest']}`) across Folds 0, 1, 2.
  2. `decision_tree` (digest: `{receipt['candidates_evaluated'][1]['candidate_digest']}`) across Folds 0, 1, 2.
- **Serial Fits Executed:** Exactly 6 serial fits total (3 folds * 2 candidates; 0 retries).
- **Evaluation Status:** `{receipt['evidence_status']}`
- **Qualified Predictive Evidence:** `{receipt['qualified_predictive_evidence']}`
- **Deterministic Winner:** `{receipt['winner_selection']['winner_learner_id']}` (OOF Balanced Accuracy: `{receipt['winner_selection']['winner_primary_oof_metric']:.6f}`, Fold Std: `{receipt['winner_selection']['winner_fold_metric_std']:.6f}`).
- **Tie-Breaking Decided By:** {receipt['winner_selection']['tie_breaking_rationale']}.
- **Zero Winner Refitting:** Winner finalist frozen into recipe `{receipt['winner_selection']['winning_recipe_id']}` without refitting on full development data.
- **Replay Prevention:** `{receipt['execution_telemetry']['replays_prevented']}/6` replay attempts rejected fail-closed.
- **Frozen Verifier Integrity:** Section 5.4 verifier SHA-256 `{receipt['frozen_verifier_sha256']}` bit-identical match verified.
- **Data Boundaries:** ZERO real data accessed, ZERO Rice data access, ZERO historical 832 examples, ZERO Foundation artifacts.

---

## 2. Resource Containment & Telemetry

- **Worker cgroup Memory Limit:** {receipt['limits']['worker_cgroup_memory_limit_mib']} MiB (`MemoryMax=192M`, `MemorySwapMax=0`)
- **Aggregate Ceiling:** {receipt['limits']['aggregate_memory_ceiling_mib']} MiB (watchdog enforced across supervisor + worker)
- **Per-Worker Deadline:** {receipt['limits']['per_worker_deadline_seconds']} seconds
- **Experiment Duration Cap:** {receipt['limits']['experiment_deadline_seconds']} seconds
- **Total Wall Clock Duration:** {receipt['execution_telemetry']['total_wall_clock_seconds']} seconds
- **TasksMax:** {receipt['limits']['tasks_max']}
- **CPU Quota:** {receipt['limits']['cpu_limit']}
- **Thread Limit:** {receipt['limits']['thread_limit']} (all threading libraries locked to 1)

---

## 3. Package File Manifest

```
"""
    for rel_path, digest in manifest_entries.items():
        report_content += f"{digest}  {rel_path}\n"
    report_content += "```\n"

    report_path = DELIVERABLE_DIR / f"{STEP_ID}_REPORT.md"
    report_path.write_text(report_content, encoding="utf-8")

    # Generate SHA256SUMS file
    sums_file = DELIVERABLE_DIR / f"{STEP_ID}_SHA256SUMS"
    with open(sums_file, "w", encoding="utf-8") as f:
        for rel_path, digest in sorted(manifest_entries.items()):
            f.write(f"{digest}  {rel_path}\n")
        f.write(f"{sha256_file(report_path)}  {STEP_ID}_REPORT.md\n")

    # Create root level tarball
    if TARBALL_PATH.exists():
        TARBALL_PATH.unlink()

    with tarfile.open(TARBALL_PATH, "w:gz") as tar:
        tar.add(DELIVERABLE_DIR, arcname=f"{STEP_ID}_deliverables")

    tar_digest = sha256_file(TARBALL_PATH)
    print(f"[*] Created tarball: {TARBALL_PATH} (SHA-256: {tar_digest})")

    # Base64 encoding for transport
    b64_path = Path(f"/home/shady/{STEP_ID}.tar.gz.b64")
    with open(TARBALL_PATH, "rb") as f_in, open(b64_path, "w", encoding="utf-8") as f_out:
        f_out.write(base64.b64encode(f_in.read()).decode("ascii"))
    print(f"[*] Created base64 archive: {b64_path}")

    # Root SHA256SUMS
    root_sums_file = WORKSPACE / f"{STEP_ID}_SHA256SUMS"
    with open(root_sums_file, "w", encoding="utf-8") as f:
        f.write(f"{tar_digest}  {STEP_ID}.tar.gz\n")
        f.write(f"{sha256_file(b64_path)}  {STEP_ID}.tar.gz.b64\n")

    # Sync to Brain Artifacts directory
    if ARTIFACT_DIR.exists():
        shutil.copy2(TARBALL_PATH, ARTIFACT_DIR / f"{STEP_ID}.tar.gz")
        shutil.copy2(b64_path, ARTIFACT_DIR / f"{STEP_ID}.tar.gz.b64")
        shutil.copy2(root_sums_file, ARTIFACT_DIR / f"{STEP_ID}_SHA256SUMS")
        shutil.copy2(report_path, ARTIFACT_DIR / f"{STEP_ID}_REPORT.md")
        print(f"[*] Synced artifacts to {ARTIFACT_DIR}")


if __name__ == "__main__":
    verify_frozen_verifier()
    build_package()
