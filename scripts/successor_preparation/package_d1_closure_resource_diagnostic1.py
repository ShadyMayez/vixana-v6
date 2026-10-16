#!/usr/bin/env python3
"""Vixana V6 — D1 Closure & Bounded Resource Diagnostic Packaging Script.

STEP_ID: VIXANA_V6_D1_CLOSURE_RESOURCE_DIAGNOSTIC1
"""

import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tarfile

WORKSPACE = Path("/home/shady/Vixana-V6-automl")
STEP_ID = "VIXANA_V6_D1_CLOSURE_RESOURCE_DIAGNOSTIC1"
DELIVERABLE_DIR = WORKSPACE / "d1_closure_resource_diagnostic1_deliverables"
TARBALL_PATH = Path(f"/home/shady/{STEP_ID}.tar.gz")
ARTIFACT_DIR = Path("/home/shady/.gemini/antigravity-cli/brain/d6466139-7a22-47dc-8cb1-6386721e0720")

FROZEN_VERIFIER_SHA256 = "37b859a63f7c85c6d112d5ec3825377ed202688cebbe644731bbcb57074058df"

FILES_TO_PACKAGE = [
    "backend/automl/v6/trusted_fixtures.py",
    "backend/automl/v6/deterministic_coordinator.py",
    "backend/main.py",
    "scripts/run_d1_resource_diagnostic.py",
    "artifacts/d1_resource_diagnostic_receipt.json",
    "artifacts/test_deterministic_coordinator_transcript.txt",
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

    # Read diagnostic receipt
    receipt_path = WORKSPACE / "artifacts/d1_resource_diagnostic_receipt.json"
    with open(receipt_path, "r", encoding="utf-8") as f:
        receipt = json.load(f)

    # Write report inside package
    report_content = f"""# Vixana V6 — D1 Closure & Bounded Resource Diagnostic Report

**STEP_ID:** `{STEP_ID}`  
**STOP_MARKER:** `VIXANA_V6_D1_CLOSURE_RESOURCE_DIAGNOSTIC1_READY_FOR_INDEPENDENT_SCIENCE_REVIEW`  
**DATE:** 2026-10-12  

---

## 1. Executive Summary

- **Strategy Priority:** Deterministic AutoML first → Modeling LLM second → Data Processing LLM third.
- **Section 5.4 Frozen Verifier Integrity:** `{FROZEN_VERIFIER_SHA256}` verified bit-identical.
- **Synthetic Provenance Hardening:** Replaced loose caller prefix checks with `GLOBAL_TRUSTED_FIXTURE_REGISTRY` binding immutable descriptors (`VIXANA_TRUSTED_FIXTURE_BINARY_V1`, `VIXANA_TRUSTED_FIXTURE_MULTICLASS_V1`, `VIXANA_TRUSTED_FIXTURE_REGRESSION_V1`, `VIXANA_TRUSTED_FIXTURE_ROBUSTNESS_V1`, `VIXANA_TRUSTED_FIXTURE_LEAKAGE_V1`) and cryptographic `content_commitment` checks in both coordinator and production adapter.
- **Fitting Bridge Preparation:** Implemented `_execute_candidate_via_worker_bridge` interface wiring fold-local preprocessing, typed modeling programs, isolated worker execution, complete OOF reconstruction, and receipts. **Disabled by default** (`enable_worker_bridge=False`, `allow_real_fitting=False`); 0 unauthorized fits executed.
- **Targeted Test Suite:** 28/28 tests passed (100%) in 16.75s, verifying full pipeline traversal, split custody, leakage fail-closed, cache keys, budget limits, direction-aware ranking, adversarial tampered fixtures, adapter rejection, and disabled bridge.
- **Gate 5 Regression Suite:** 23/23 tests passed (100%) in 15.52s.
- **Single Bounded Native Diagnostic:** Executed exactly once under authorized boundaries (192 MiB worker limit, 256 MiB aggregate, 1 CPU quota, TasksMax=16, 0 swap, 1024 MiB host free memory floor, 25 PSI ceiling).
  - Preflight host checks: MemAvailable 5,704 MiB, MemFree 1,153 MiB, memory PSI 0.0, cpu PSI 10.41 (All PASSED).
  - Execution outcome: `TIMEOUT_EXPIRED` (wall-clock 5.0451s vs 5.0s deadline).
  - Measured feasibility conclusion: **`INFEASIBLE_EXCEEDED_BUDGET`** under the authorized 5.0s cold-start deadline with 1 CPU quota. Heavy scientific stack cold import exceeds 5.0 seconds under 1 CPU quota. Zero estimator fits were invoked.

---

## 2. File Inventory & SHA-256 Digest Manifest

"""
    for rel_path, digest in sorted(manifest_entries.items()):
        report_content += f"- `{rel_path}`: `{digest}`\n"

    report_content += f"""
---

## 3. Diagnostic Receipt Record

```json
{json.dumps(receipt, indent=2)}
```

---

## 4. Test Transcript Record

```
{Path(WORKSPACE / "artifacts/test_deterministic_coordinator_transcript.txt").read_text(encoding="utf-8")}
```
"""

    report_path = DELIVERABLE_DIR / "D1_CLOSURE_RESOURCE_DIAGNOSTIC1_REPORT.md"
    report_path.write_text(report_content, encoding="utf-8")
    report_digest = sha256_file(report_path)
    manifest_entries["D1_CLOSURE_RESOURCE_DIAGNOSTIC1_REPORT.md"] = report_digest
    print(f"  + D1_CLOSURE_RESOURCE_DIAGNOSTIC1_REPORT.md: {report_digest}")

    # Write SHA256SUMS
    manifest_file = DELIVERABLE_DIR / "SHA256SUMS"
    with open(manifest_file, "w", encoding="utf-8") as f:
        for p, d in sorted(manifest_entries.items()):
            f.write(f"{d}  {p}\n")
    print(f"[*] Manifest written to {manifest_file}")

    # Build tar.gz
    print(f"[*] Creating tarball at {TARBALL_PATH}...")
    with tarfile.open(TARBALL_PATH, "w:gz") as tar:
        tar.add(DELIVERABLE_DIR, arcname=STEP_ID)

    tar_digest = sha256_file(TARBALL_PATH)
    print(f"[*] Tarball created. SHA-256: {tar_digest}")

    # Copy to artifacts directory
    if ARTIFACT_DIR.exists():
        artifact_tar = ARTIFACT_DIR / f"{STEP_ID}.tar.gz"
        shutil.copy2(TARBALL_PATH, artifact_tar)
        print(f"[*] Copied tarball to {artifact_tar}")

        # Base64 encode
        b64_content = base64.b64encode(TARBALL_PATH.read_bytes()).decode("ascii")
        artifact_b64 = ARTIFACT_DIR / f"{STEP_ID}.tar.gz.b64"
        artifact_b64.write_text(b64_content, encoding="utf-8")
        print(f"[*] Base64 artifact written to {artifact_b64}")

    return tar_digest, manifest_entries


if __name__ == "__main__":
    verify_frozen_verifier()
    tar_digest, manifest_entries = build_package()
    print("[*] Packaging complete successfully.")
