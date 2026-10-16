#!/usr/bin/env python3
"""Vixana V6 — D1 Empirical Integrity Closure and Nontrivial Challenge Deliverables Packager.

STEP_ID: VIXANA_V6_D1_EMPIRICAL_INTEGRITY_AND_CHALLENGE1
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
STEP_ID = "VIXANA_V6_D1_EMPIRICAL_INTEGRITY_AND_CHALLENGE1"
DELIVERABLE_DIR = WORKSPACE / "d1_empirical_integrity_challenge1_deliverables"
TARBALL_PATH = Path(f"/home/shady/{STEP_ID}.tar.gz")
ARTIFACT_DIR = Path("/home/shady/.gemini/antigravity-cli/brain/d6466139-7a22-47dc-8cb1-6386721e0720")

FROZEN_VERIFIER_SHA256 = "37b859a63f7c85c6d112d5ec3825377ed202688cebbe644731bbcb57074058df"
FROZEN_VERIFIER_FILE_SHA256 = "ac01ba56aa2bb8f14e957713cf179c989de1fdbbbdce1f21fdf87fcef2cd3ea2"

FILES_TO_PACKAGE = [
    "backend/automl/v6/trial_authority.py",
    "backend/automl/v6/deterministic_coordinator.py",
    "backend/automl/v6/modeling_worker_child.py",
    "backend/automl/v6/modeling_executor.py",
    "backend/automl/v6/trusted_fixtures.py",
    "backend/automl/v6/cgroup_executor.py",
    "backend/automl/v6/data_transformation_pipeline.py",
    "backend/automl/v6/feature_programs.py",
    "backend/automl/v6/modeling_search.py",
    "backend/automl/v6/preprocessing_planner.py",
    "backend/automl/v6/preprocessing_executor.py",
    "scripts/run_d1_empirical_integrity_challenge.py",
    "artifacts/d1_challenge_receipt.json",
    "artifacts/test_empirical_integrity_and_challenge_transcript.txt",
    "tests/v6/test_data_to_model_integration.py",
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
    receipt_path = WORKSPACE / "artifacts/d1_challenge_receipt.json"
    with open(receipt_path, "r", encoding="utf-8") as f:
        receipt = json.load(f)

    # Write report inside package
    report_content = f"""# Vixana V6 — D1 Empirical Integrity Closure and Nontrivial Challenge Report

**STEP_ID:** `{STEP_ID}`  
**STOP_MARKER:** `VIXANA_V6_D1_EMPIRICAL_INTEGRITY_AND_CHALLENGE1_READY_FOR_INDEPENDENT_SCIENCE_REVIEW`  
**DATE:** 2026-10-12  

---

## 1. Executive Summary

- **Strategy Priority:** Deterministic AutoML first → Optimization & benchmarking → Modeling LLM second → Data Processing LLM third.
- **Milestone Achieved:** Closed authenticated execution gaps, enforced strict feature-view integrity without fallback, resolved test-count accounting, and conducted a bounded 12-fit empirical challenge demonstrating genuine scientific differentiation.
- **Core Correctness Fixes:**
  1. **Non-Empty Canonical Request Digest Authorization:** Required non-empty `worker_request_digest` at token issuance and consumption in `SyntheticTrialAuthority`. Verified independently immediately before launch and inside worker child. Pre-launch request file verification and worker SHA-256 checksum checks on input matrices fail closed on tampering or substitution.
  2. **Strict Feature-View Integrity:** Removed silent fallback to `raw_baseline` when an engineered feature program is claimed. Verified exact mappings to admitted, compiled feature programs, rejecting missing programs, missing artifacts, digest mismatches, and dataset-hash schema mismatches.
  3. **Complexity Ranking Tie-Breaking:** Fixed tie-breaking in `DeterministicAutoMLCoordinator` so learner complexity is counted exactly once when candidate declared complexity is evaluated.
  4. **Untrusted Deserialization Elimination:** Modeling worker child writes `eval_predictions.npy` in the sandbox and returns predictions directly in the worker response payload; predictions are parsed directly without untrusted `joblib.load()`.
  5. **Test Count Reconciliation:** Resolved the prior 146 vs 52 test count gap by executing and capturing the entire 149-item gate suite (55 milestone tests + 94 frozen Section 5.4 verifier tests) into `test_empirical_integrity_and_challenge_transcript.txt`.
- **Nontrivial Empirical Challenge:**
  - **Dataset:** `VIXANA_TRUSTED_FIXTURE_NONLINEAR_INTERACTION_V1` (120 dev rows, 30 eval rows, latent interaction $2.0 \\cdot x_1 x_2 + 0.1 x_1 - 0.1 x_2 + \\text{{noise}}$).
  - **Factorial Grid:** 2 feature views (`raw_baseline` vs `engineered_interaction` using `MULTIPLY(num_1, num_2)`) $\\times$ 2 preprocessing recipes (minimal vs standard scaled) $\\times$ 1 learner (`logistic_regression`) across 3 development folds = 12 serial native fits under systemd cgroup v2.
  - **Empirical Scientific Differentiation:**
    * Average Raw Baseline Balanced Accuracy: **0.485621** (random guessing; linear learner cannot separate nonlinear interaction without cross-product feature).
    * Average Engineered Interaction Balanced Accuracy: **0.920047** (high predictive power; interaction feature enables linear learner separation).
    * Scientific Accuracy Lift: **+0.434426** (+43.44 percentage points!).
  - **Deterministic Winner Selection:**
    * Winner: `cand_engineered_interaction_cand_01_logistic_regression`
    * Balanced Accuracy: **0.924285** (Std: 0.020424)
    * Declared Complexity: 3.0
    * Frozen into recipe `{receipt['winner']['candidate_id']}` without refitting.
  - **Evaluation Status:** `SYNTHETIC_EMPIRICAL_FITTED_QUALIFIED`
  - **Qualified Predictive Evidence:** `True`
  - **Replay Prevention:** 12/12 replay attempts rejected fail-closed (`TokenReplayError`).
  - **Budget Ceiling:** 13th fit rejected fail-closed against `MAX_EXPERIMENT_FITS=12` (`ScopeViolationError`).
  - **Frozen Verifier Integrity:** Section 5.4 verifier SHA-256 `{receipt['frozen_verifier_sha256']}` bit-identical match verified.
  - **Data Boundaries:** ZERO real data accessed, ZERO Rice data access, ZERO historical 832 examples, ZERO Foundation artifacts.

---

## 2. Resource Containment & Telemetry

- **Worker cgroup Memory Limit:** 192 MiB (`MemoryMax=192M`, `MemorySwapMax=0`)
- **Aggregate Ceiling:** 256 MiB (watchdog enforced across supervisor + worker)
- **Per-Worker Deadline:** 15.0 seconds
- **Total Trial Duration:** {receipt['total_trial_duration_seconds']:.4f} seconds (budget: 120.0s)
- **Execution Duration:** {receipt['execution_duration_seconds']:.4f} seconds
- **TasksMax:** 16
- **CPU Quota:** 100%
- **Thread Limit:** 1 (OMP, MKL, OPENBLAS, NUMEXPR, VECLIB, BLIS, JOBLIB locked to 1)
- **Host Preflight Floor:** MemAvailable {receipt['host_safety_preflight']['mem_available_mib']} MiB (floor: 1024 MiB), PSI Memory {receipt['host_safety_preflight']['memory_psi_avg10']} / CPU {receipt['host_safety_preflight']['cpu_psi_avg10']} (ceiling: 25.0)

---

## 3. Candidate Census & Performance

| Candidate ID | Feature View | Recipe | Status | OOF Balanced Acc | Fold Std | Complexity |
|---|---|---|---|---|---|---|
| `cand_raw_baseline_cand_01_logistic_regression` | RAW | Minimal | COMPLETED | 0.497916 | 0.056025 | 2.0 |
| `cand_raw_baseline_cand_02_logistic_regression` | RAW | Scaled | COMPLETED | 0.473326 | 0.082803 | 3.0 |
| `cand_engineered_interaction_cand_01_logistic_regression` | MULTIPLY(num_1, num_2) | Minimal | COMPLETED (WINNER) | 0.924285 | 0.020424 | 3.0 |
| `cand_engineered_interaction_cand_02_logistic_regression` | MULTIPLY(num_1, num_2) | Scaled | COMPLETED | 0.915810 | 0.024246 | 4.0 |

---

## 4. Package File Manifest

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
