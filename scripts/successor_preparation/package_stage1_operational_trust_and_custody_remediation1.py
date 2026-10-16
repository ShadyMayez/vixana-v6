#!/usr/bin/env python3
"""
Vixana V6 — Package Gate 4 Stage 1 Operational Trust and Custody Remediation 1 Deliverables
STEP_ID: VIXANA_V6_DESIGN2_GATE4_STAGE1_OPERATIONAL_TRUST_AND_CUSTODY_REMEDIATION1
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

WORKSPACE = Path("/home/shady/Vixana-V6-automl")
STEP_ID = "VIXANA_V6_DESIGN2_GATE4_STAGE1_OPERATIONAL_TRUST_AND_CUSTODY_REMEDIATION1"
DELIVERABLE_DIR = Path(f"/home/shady/{STEP_ID}")
TARBALL_PATH = Path(f"/home/shady/{STEP_ID}.tar.gz")

FROZEN_VERIFIER_SHA256 = "37b859a63f7c85c6d112d5ec3825377ed202688cebbe644731bbcb57074058df"


def verify_embedded_verifier():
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
    print(f"[*] Verified embedded Section 5.4 verifier SHA-256: {h}")


def run_suite(cmd_args, expected_pass_count, desc):
    print(f"[*] Running {desc}...")
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-v"] + cmd_args,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        cwd=str(WORKSPACE)
    )
    print(proc.stdout)
    assert proc.returncode == 0, f"{desc} failed with exit code {proc.returncode}"
    assert f"{expected_pass_count} passed" in proc.stdout, f"{desc} did not report {expected_pass_count} passed"
    print(f"[*] {desc} PASSED: {expected_pass_count}/{expected_pass_count}")
    return proc.stdout


def run_wal_reproduction():
    print("[*] Running WAL corruption remediation demonstration script...")
    repro_script = WORKSPACE / "scripts/successor_preparation/demonstrate_wal_corruption_remediation.py"
    proc = subprocess.run(
        [sys.executable, str(repro_script)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        cwd=str(WORKSPACE)
    )
    print(proc.stdout)
    assert proc.returncode == 0, f"Reproduction script failed with exit code {proc.returncode}"
    return proc.stdout


def main():
    print(f"=== Starting Packaging for {STEP_ID} ===")
    verify_embedded_verifier()

    # 1. Run Stage 1 operational suite (43 tests)
    stage1_tests = [
        "tests/v6/stage1_operational/test_stage1_durable_wal.py",
        "tests/v6/stage1_operational/test_stage1_host_ipc.py",
        "tests/v6/stage1_operational/test_stage1_separate_process_daemon.py",
        "tests/v6/stage1_operational/test_stage1_worker_sandbox.py",
        "tests/v6/stage1_operational/test_stage1_population_admission_scenarios.py",
        "tests/v6/stage1_operational/test_stage1_end_to_end_integration.py",
    ]
    stage1_transcript = run_suite(stage1_tests, 43, "Stage 1 Operational Test Suite (43 tests)")

    # 2. Run Gate 3 non-regression suite (111 tests)
    gate3_tests = [
        "tests/v6/test_prospective_protocol_synthetic.py",
        "tests/v6/test_host_trust_origin_isolation.py",
    ]
    gate3_transcript = run_suite(gate3_tests, 111, "Gate 3 Non-Regression Synthetic Suite (111 tests)")

    # 3. Run WAL reproduction script
    wal_repro_transcript = run_wal_reproduction()

    # 4. Clean and create deliverable directory
    if DELIVERABLE_DIR.exists():
        shutil.rmtree(DELIVERABLE_DIR)
    DELIVERABLE_DIR.mkdir(parents=True, exist_ok=True)

    # Subdirectories
    (DELIVERABLE_DIR / "src").mkdir(parents=True, exist_ok=True)
    (DELIVERABLE_DIR / "tests" / "stage1_operational").mkdir(parents=True, exist_ok=True)
    (DELIVERABLE_DIR / "tests" / "gate3_baseline").mkdir(parents=True, exist_ok=True)
    (DELIVERABLE_DIR / "docs").mkdir(parents=True, exist_ok=True)
    (DELIVERABLE_DIR / "scripts").mkdir(parents=True, exist_ok=True)
    (DELIVERABLE_DIR / "transcripts").mkdir(parents=True, exist_ok=True)

    # 5. Copy source files
    src_files = [
        "backend/automl/v6/stage1_operational/wal.py",
        "backend/automl/v6/stage1_operational/hostd.py",
        "backend/automl/v6/stage1_operational/sandbox.py",
    ]
    for sf in src_files:
        shutil.copy2(WORKSPACE / sf, DELIVERABLE_DIR / "src" / Path(sf).name)

    # 6. Copy test files
    for tf in stage1_tests:
        shutil.copy2(WORKSPACE / tf, DELIVERABLE_DIR / "tests" / "stage1_operational" / Path(tf).name)

    for gf in gate3_tests:
        shutil.copy2(WORKSPACE / gf, DELIVERABLE_DIR / "tests" / "gate3_baseline" / Path(gf).name)

    # 7. Copy scripts
    shutil.copy2(WORKSPACE / "scripts/verify_pilot_candidate_manifest.py", DELIVERABLE_DIR / "scripts" / "verify_pilot_candidate_manifest.py")
    shutil.copy2(WORKSPACE / "scripts/successor_preparation/demonstrate_wal_corruption_remediation.py", DELIVERABLE_DIR / "scripts" / "demonstrate_wal_corruption_remediation.py")

    # 8. Copy documentation files
    doc_files = [
        "docs/architecture/v6/gate4_readiness/STAGE1_FEDORA_PREFLIGHT.md",
        "docs/architecture/v6/gate4_readiness/HOSTD_IMPLEMENTATION_AND_IPC_CONTRACT.md",
        "docs/architecture/v6/gate4_readiness/DURABLE_WAL_RECOVERY_REPORT.md",
        "docs/architecture/v6/gate4_readiness/WORKER_SANDBOX_KERNEL_EVIDENCE.md",
        "docs/architecture/v6/gate4_readiness/END_TO_END_SYNTHETIC_RUN_REPORT.md",
        "docs/architecture/v6/gate4_readiness/FAILED_WORKER_EVIDENCE_CUSTODY_SPEC.md",
        "docs/architecture/v6/gate4_readiness/STAGE1_THREAT_MODEL_AND_LIMITATIONS.md",
        "docs/architecture/v6/gate4_readiness/SCIENCE_STAGE1_QUALIFICATION_REQUEST.md",
    ]
    for df in doc_files:
        shutil.copy2(WORKSPACE / df, DELIVERABLE_DIR / "docs" / Path(df).name)

    # 9. Write execution transcripts
    (DELIVERABLE_DIR / "transcripts" / "stage1_operational_pytest.log").write_text(stage1_transcript, encoding="utf-8")
    (DELIVERABLE_DIR / "transcripts" / "gate3_synthetic_pytest.log").write_text(gate3_transcript, encoding="utf-8")
    (DELIVERABLE_DIR / "transcripts" / "wal_corruption_reproduction.log").write_text(wal_repro_transcript, encoding="utf-8")

    # 10. Write qualification summary
    summary_text = f"""===============================================================================
VIXANA V6 — STAGE 1 OPERATIONAL TRUST AND CUSTODY REMEDIATION 1 SUMMARY
STEP_ID: {STEP_ID}
===============================================================================

1. VERIFICATION RESULTS:
   - Section 5.4 Frozen Verifier SHA-256: {FROZEN_VERIFIER_SHA256} (MATCH)
   - Stage 1 Operational Tests: 43 / 43 PASS
     * Durable WAL Recovery & Corrupted Frame Fail-Closed (12/12 PASS)
     * Host Authority IPC & Mandatory Pinned Key (13/13 PASS)
     * Separate OS Process Daemon Isolation (1/1 PASS)
     * Worker Sandbox Kernel Containment (MemorySwapMax=0, Result=oom-kill) (10/10 PASS)
     * Population Admission Scenarios on Frozen Verifier (6/6 PASS)
     * Cross-Process End-to-End Integration (1/1 PASS)
   - Gate 3 Synthetic Baseline Non-Regression: 111 / 111 PASS
     * Baseline Prospective Synthetic (94/94 PASS)
     * Host Trust Origin Isolation (17/17 PASS)
   - Total Automated Tests Verified: 154 / 154 PASS
   - WAL Corruption Remediation Script: PASS (demonstrated fail-closed recovery)

2. REMEDIATION ACHIEVEMENTS:
   - Defect 1: WAL Silent Rollback Eliminated
     * Complete corrupted frames (file_len - offset >= 92 + plen) strictly raise WALCorruptionError
     * Incomplete trailing writes (< 92 or < 92 + plen) safely truncated
     * Zero silent rollback of completed writes
   - Defect 2: Stage 1 E2E Reconnected to Frozen Science Verifier
     * Canonicalized and ranked via PopulationRankingVerifier
     * 6 committed scenarios fully verified without touching frozen code
   - Defect 3: Honest Failed Worker Custody
     * Fabricated worker signatures ("00"*64) proven rejected (UNAUTHENTICATED_CANDIDATE_REJECTED)
     * Detailed custody specification authored (FAILED_WORKER_EVIDENCE_CUSTODY_SPEC.md)
   - Defect 4: Separate OS Process Host Daemon Boundary
     * CLI entrypoint (python3 -m backend.automl.v6.stage1_operational.hostd)
     * Distinct PIDs, zero client private key leakage, survives SIGTERM and restart
     * Mandatory pinned authority public key in client (MISSING_PINNED_AUTHORITY_KEY)
   - Defect 5: Honest Containment & Memory Limits
     * MemorySwapMax=0 prevents zram swap expansion
     * Supervisor verifies Result=oom-kill from systemd scope
     * Filesystem isolation honestly classified as NOT YET QUALIFIED under unprivileged Stage 1
     * Receipt locking honestly classified as POSIX DAC 0400 read-only
   - Defect 6: Exact Count Reconciliation
     * 30 successes, 2 failures, 16 admitted, 16 rejected

3. SCOPE & LIMITATIONS:
   - Qualified under unprivileged UID 1000 on Fedora Linux 44 (Linux 7.1.13)
   - Strictly ZERO access to foundation_5_10b weights, real datasets, or production credentials
===============================================================================
"""
    (DELIVERABLE_DIR / "QUALIFICATION_SUMMARY.txt").write_text(summary_text, encoding="utf-8")

    # 11. Generate SHA256SUMS
    print("[*] Generating SHA256SUMS...")
    manifest_lines = []
    for root, _, files in os.walk(DELIVERABLE_DIR):
        for f in sorted(files):
            fp = Path(root) / f
            rel_path = fp.relative_to(DELIVERABLE_DIR)
            h = hashlib.sha256(fp.read_bytes()).hexdigest()
            manifest_lines.append(f"{h}  {rel_path}")

    manifest_content = "\n".join(manifest_lines) + "\n"
    (DELIVERABLE_DIR / "SHA256SUMS").write_text(manifest_content, encoding="utf-8")
    print(f"[*] Manifest written ({len(manifest_lines)} entries).")

    # 12. Create tar.gz archive
    print(f"[*] Creating {TARBALL_PATH}...")
    with tarfile.open(TARBALL_PATH, "w:gz") as tar:
        tar.add(DELIVERABLE_DIR, arcname=STEP_ID)

    tarball_hash = hashlib.sha256(TARBALL_PATH.read_bytes()).hexdigest()
    tarball_size = TARBALL_PATH.stat().st_size
    print(f"[*] Archive created successfully:")
    print(f"    Path:    {TARBALL_PATH}")
    print(f"    Size:    {tarball_size:,} bytes")
    print(f"    SHA-256: {tarball_hash}")
    print(f"=== Packaging Complete ===")


if __name__ == "__main__":
    main()
