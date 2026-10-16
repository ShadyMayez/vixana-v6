#!/usr/bin/env python3
"""
Vixana V6 — Package Supervisor Resource and Evidence Boundary Closure Deliverables
STEP_ID: VIXANA_V6_STAGE1_SUPERVISOR_RESOURCE_AND_EVIDENCE_BOUNDARY_CLOSURE1

Packages the complete, verified supervisor resource and evidence boundary deliverable:
- Hardened sandbox.py and preflight_launcher.py with immutable resource ceilings,
  authenticated evidence qualification, runtime directory confinement, and machine-wide concurrency limits
- 12 new dedicated non-destructive regression tests (test_stage1_parent_output_and_receipt_fail_closed.py)
- Full Stage 1 operational suite (79 passed, 2 deselected)
- Gate 3 synthetic baseline non-regression suite (111 passed)
- Full execution transcripts without unevidenced claims
- Comprehensive documentation, unified diff, and SHA-256 manifest
"""

import os
import sys
import shutil
import hashlib
import tarfile
import subprocess
from pathlib import Path

WORKSPACE = Path("/home/shady/Vixana-V6-automl")
STEP_ID = "VIXANA_V6_STAGE1_SUPERVISOR_RESOURCE_AND_EVIDENCE_BOUNDARY_CLOSURE1"
DELIVERABLE_DIR = Path(f"/home/shady/{STEP_ID}")
TARBALL_PATH = Path(f"/home/shady/{STEP_ID}.tar.gz")

FROZEN_VERIFIER_SHA256 = "37b859a63f7c85c6d112d5ec3825377ed202688cebbe644731bbcb57074058df"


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
    print(f"[*] Verified embedded Section 5.4 verifier SHA-256: {h}")


def run_stage1_operational_tests():
    print("[*] Running Stage 1 operational tests (79 tests selected, 2 destructive deselected)...")
    cmd = [sys.executable, "-m", "pytest", "tests/v6/stage1_operational/", "-v"]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=str(WORKSPACE))
    print(proc.stdout)
    assert proc.returncode == 0, f"Stage 1 operational tests failed: exit code {proc.returncode}"
    assert "79 passed, 2 deselected" in proc.stdout, "Unexpected test result for Stage 1 operational suite"
    print("[*] Stage 1 Operational tests PASSED: 79 passed, 2 deselected.")
    return proc.stdout


def run_gate3_baseline_tests():
    print("[*] Running Gate 3 synthetic baseline tests (111 tests)...")
    cmd = [
        sys.executable, "-m", "pytest",
        "tests/v6/test_prospective_protocol_synthetic.py",
        "tests/v6/test_host_trust_origin_isolation.py",
        "-v"
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=str(WORKSPACE))
    print(proc.stdout)
    assert proc.returncode == 0, f"Gate 3 baseline tests failed: exit code {proc.returncode}"
    assert "111 passed" in proc.stdout, "Unexpected test result for Gate 3 baseline suite"
    print("[*] Gate 3 synthetic baseline tests PASSED: 111 passed.")
    return proc.stdout


def check_systemd_status():
    print("[*] Checking systemd transient scope status...")
    proc = subprocess.run(
        ["systemctl", "--user", "list-units", "vixana-*", "--all"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    )
    failed_proc = subprocess.run(
        ["systemctl", "--user", "list-units", "--state=failed"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    )
    status_output = f"--- VIXANA UNITS ---\n{proc.stdout}\n--- FAILED UNITS ---\n{failed_proc.stdout}\n"
    assert "0 loaded units listed" in proc.stdout or "0 units listed" in proc.stdout or proc.stdout.strip() == "", "Leaked vixana units found"
    assert "0 loaded units listed" in failed_proc.stdout or "0 units listed" in failed_proc.stdout or failed_proc.stdout.strip() == "", "Failed units found"
    print("[*] Confirmed zero leaked units and zero failed units in systemd.")
    return status_output


def generate_unified_diff():
    print("[*] Generating unified diff VIXANA_STAGE1_SUPERVISOR_BOUNDARY.diff...")
    diff_target = WORKSPACE / "VIXANA_STAGE1_SUPERVISOR_BOUNDARY.diff"
    
    parts = []
    
    # 1. Tracked changes: pytest.ini
    p_diff = subprocess.run(["git", "diff", "pytest.ini"], capture_output=True, text=True, cwd=str(WORKSPACE))
    if p_diff.stdout.strip():
        parts.append(p_diff.stdout)
        
    # 2. Key Stage 1 files
    key_files = [
        "backend/automl/v6/stage1_operational/preflight_launcher.py",
        "backend/automl/v6/stage1_operational/sandbox.py",
        "tests/v6/stage1_operational/test_stage1_worker_sandbox.py",
        "tests/v6/stage1_operational/test_stage1_parent_memory_and_output_bounds.py",
        "tests/v6/stage1_operational/test_stage1_parent_output_and_receipt_fail_closed.py",
        "tests/v6/stage1_operational/test_stage1_end_to_end_integration.py",
    ]
    for rel_path in key_files:
        f_path = WORKSPACE / rel_path
        if f_path.exists():
            check_tracked = subprocess.run(["git", "ls-files", rel_path], capture_output=True, text=True, cwd=str(WORKSPACE))
            if check_tracked.stdout.strip():
                d = subprocess.run(["git", "diff", rel_path], capture_output=True, text=True, cwd=str(WORKSPACE))
                if d.stdout.strip():
                    parts.append(d.stdout)
            else:
                content = f_path.read_text(encoding="utf-8")
                lines = content.splitlines(keepends=True)
                diff_hdr = (
                    f"diff --git a/{rel_path} b/{rel_path}\n"
                    f"new file mode 100644\n"
                    f"--- /dev/null\n"
                    f"+++ b/{rel_path}\n"
                    f"@@ -0,0 +1,{len(lines)} @@\n"
                )
                diff_body = "".join(f"+{l}" for l in lines)
                parts.append(diff_hdr + diff_body + "\n")
                
    full_diff = "\n".join(parts)
    diff_target.write_text(full_diff, encoding="utf-8")
    print(f"[*] Unified diff written ({len(full_diff.splitlines())} lines).")
    return diff_target


def main():
    print(f"=== Starting Packaging for {STEP_ID} ===")
    verify_frozen_verifier()
    stage1_log = run_stage1_operational_tests()
    gate3_log = run_gate3_baseline_tests()
    systemd_log = check_systemd_status()
    diff_file = generate_unified_diff()

    # Clean previous deliverable dir and tarball
    if DELIVERABLE_DIR.exists():
        shutil.rmtree(DELIVERABLE_DIR)
    if TARBALL_PATH.exists():
        TARBALL_PATH.unlink()

    DELIVERABLE_DIR.mkdir(parents=True, exist_ok=True)
    (DELIVERABLE_DIR / "transcripts").mkdir(parents=True, exist_ok=True)
    (DELIVERABLE_DIR / "backend/automl/v6/stage1_operational").mkdir(parents=True, exist_ok=True)
    (DELIVERABLE_DIR / "tests/v6/stage1_operational").mkdir(parents=True, exist_ok=True)
    (DELIVERABLE_DIR / "tests/v6").mkdir(parents=True, exist_ok=True)
    (DELIVERABLE_DIR / "scripts/successor_preparation").mkdir(parents=True, exist_ok=True)

    # 1. Copy source files
    src_files = [
        ("backend/automl/v6/stage1_operational/preflight_launcher.py", "backend/automl/v6/stage1_operational/preflight_launcher.py"),
        ("backend/automl/v6/stage1_operational/sandbox.py", "backend/automl/v6/stage1_operational/sandbox.py"),
        ("backend/automl/v6/stage1_operational/hostd.py", "backend/automl/v6/stage1_operational/hostd.py"),
        ("backend/automl/v6/stage1_operational/wal.py", "backend/automl/v6/stage1_operational/wal.py"),
        ("pytest.ini", "pytest.ini"),
    ]
    for rel_src, rel_dst in src_files:
        shutil.copy2(WORKSPACE / rel_src, DELIVERABLE_DIR / rel_dst)

    # 2. Copy test files (all 9 Stage 1 modules + Gate 3 baseline)
    test_files = [
        ("tests/v6/stage1_operational/test_stage1_parent_output_and_receipt_fail_closed.py", "tests/v6/stage1_operational/test_stage1_parent_output_and_receipt_fail_closed.py"),
        ("tests/v6/stage1_operational/test_stage1_parent_memory_and_output_bounds.py", "tests/v6/stage1_operational/test_stage1_parent_memory_and_output_bounds.py"),
        ("tests/v6/stage1_operational/test_stage1_memory_containment_fail_closed.py", "tests/v6/stage1_operational/test_stage1_memory_containment_fail_closed.py"),
        ("tests/v6/stage1_operational/test_stage1_worker_sandbox.py", "tests/v6/stage1_operational/test_stage1_worker_sandbox.py"),
        ("tests/v6/stage1_operational/test_stage1_end_to_end_integration.py", "tests/v6/stage1_operational/test_stage1_end_to_end_integration.py"),
        ("tests/v6/stage1_operational/test_stage1_host_ipc.py", "tests/v6/stage1_operational/test_stage1_host_ipc.py"),
        ("tests/v6/stage1_operational/test_stage1_durable_wal.py", "tests/v6/stage1_operational/test_stage1_durable_wal.py"),
        ("tests/v6/stage1_operational/test_stage1_population_admission_scenarios.py", "tests/v6/stage1_operational/test_stage1_population_admission_scenarios.py"),
        ("tests/v6/stage1_operational/test_stage1_separate_process_daemon.py", "tests/v6/stage1_operational/test_stage1_separate_process_daemon.py"),
        ("tests/v6/test_prospective_protocol_synthetic.py", "tests/v6/test_prospective_protocol_synthetic.py"),
        ("tests/v6/test_host_trust_origin_isolation.py", "tests/v6/test_host_trust_origin_isolation.py"),
    ]
    for rel_src, rel_dst in test_files:
        shutil.copy2(WORKSPACE / rel_src, DELIVERABLE_DIR / rel_dst)

    # 3. Copy helper scripts
    helper_files = [
        ("scripts/verify_pilot_candidate_manifest.py", "scripts/verify_pilot_candidate_manifest.py"),
        ("scripts/successor_preparation/demonstrate_wal_corruption_remediation.py", "scripts/successor_preparation/demonstrate_wal_corruption_remediation.py"),
    ]
    for rel_src, rel_dst in helper_files:
        shutil.copy2(WORKSPACE / rel_src, DELIVERABLE_DIR / rel_dst)

    # 4. Copy diff files
    shutil.copy2(diff_file, DELIVERABLE_DIR / "VIXANA_STAGE1_SUPERVISOR_BOUNDARY.diff")

    # 5. Copy remediation and architectural documentation
    docs = [
        "SUPERVISOR_RESOURCE_AND_EVIDENCE_BOUNDARY_EVIDENCE.md",
        "PARENT_OUTPUT_AND_RECEIPT_FAIL_CLOSED_EVIDENCE.md",
        "PARENT_MEMORY_AND_OUTPUT_BOUNDS_EVIDENCE.md",
        "FEDORA_OOM_INCIDENT_ANALYSIS.md",
        "MEMORY_SAFE_SANDBOX_CHANGES.md",
        "DESKTOP_STABILITY_VERIFICATION.md",
        "CGROUP_ENFORCEMENT_EVIDENCE.md",
        "WORKER_SANDBOX_KERNEL_EVIDENCE.md",
        "HOSTD_IMPLEMENTATION_AND_IPC_CONTRACT.md",
        "DURABLE_LEDGER_DESIGN.md",
        "DURABLE_WAL_RECOVERY_REPORT.md",
        "END_TO_END_SYNTHETIC_RUN_REPORT.md",
        "FAILED_WORKER_EVIDENCE_CUSTODY_SPEC.md",
        "STAGE1_THREAT_MODEL_AND_LIMITATIONS.md",
        "STAGE1_RESOURCE_BUDGET.md",
        "STAGE1_FEDORA_PREFLIGHT.md",
        "WORKER_ISOLATION_PLAN.md",
        "OPERATIONAL_TRUST_BOUNDARY.md",
        "FIRST_PROSPECTIVE_PILOT_PLAN.md",
        "PROSPECTIVE_ADMISSION_PREREQUISITES.md",
        "GATE4_READINESS_MATRIX.md",
        "GATE4_OWNER_AUTHORIZATION_PROPOSAL.md",
        "SCIENCE_STAGE1_QUALIFICATION_REQUEST.md",
    ]
    for d in docs:
        if (WORKSPACE / d).exists():
            shutil.copy2(WORKSPACE / d, DELIVERABLE_DIR / d)

    # 6. Write transcripts
    (DELIVERABLE_DIR / "transcripts/stage1_operational_tests.txt").write_text(stage1_log, encoding="utf-8")
    (DELIVERABLE_DIR / "transcripts/gate3_baseline_tests.txt").write_text(gate3_log, encoding="utf-8")
    (DELIVERABLE_DIR / "transcripts/systemd_scopes.txt").write_text(systemd_log, encoding="utf-8")

    # 7. Write combined execution transcript
    combined_transcript = (
        f"===============================================================================\n"
        f"VIXANA V6 — SAFE OPERATIONAL TEST EXECUTION TRANSCRIPT\n"
        f"STEP_ID: {STEP_ID}\n"
        f"DATE: 2026-10-11\n"
        f"===============================================================================\n\n"
        f"--- PART 1: STAGE 1 OPERATIONAL SAFE TESTS (79 PASSED, 2 DESELECTED) ---\n"
        f"{stage1_log}\n\n"
        f"--- PART 2: GATE 3 SYNTHETIC BASELINE TESTS (111 PASSED) ---\n"
        f"{gate3_log}\n\n"
        f"--- PART 3: SYSTEMD SCOPE RESIDUAL VERIFICATION ---\n"
        f"{systemd_log}\n"
    )
    (DELIVERABLE_DIR / "SAFE_SUPERVISOR_RESOURCE_AND_EVIDENCE_BOUNDARY_EXECUTION_TRANSCRIPT.txt").write_text(combined_transcript, encoding="utf-8")
    (WORKSPACE / "SAFE_SUPERVISOR_RESOURCE_AND_EVIDENCE_BOUNDARY_EXECUTION_TRANSCRIPT.txt").write_text(combined_transcript, encoding="utf-8")

    # 8. Generate SHA256SUMS manifest inside deliverable directory
    print("[*] Generating SHA256SUMS manifest...")
    manifest_lines = []
    for root, _, files in sorted(os.walk(DELIVERABLE_DIR)):
        for f in sorted(files):
            if f == "SHA256SUMS":
                continue
            full_path = Path(root) / f
            rel_path = full_path.relative_to(DELIVERABLE_DIR)
            h = hashlib.sha256(full_path.read_bytes()).hexdigest()
            manifest_lines.append(f"{h}  {rel_path}")

    manifest_text = "\n".join(manifest_lines) + "\n"
    (DELIVERABLE_DIR / "SHA256SUMS").write_text(manifest_text, encoding="utf-8")
    print(f"[*] Manifest written ({len(manifest_lines)} entries).")

    # 9. Create deliverable tarball
    print(f"[*] Creating compressed archive {TARBALL_PATH}...")
    with tarfile.open(TARBALL_PATH, "w:gz") as tar:
        tar.add(DELIVERABLE_DIR, arcname=STEP_ID)

    tar_hash = hashlib.sha256(TARBALL_PATH.read_bytes()).hexdigest()
    tar_size = TARBALL_PATH.stat().st_size
    print(f"[*] Archive created successfully!")
    print(f"    Path:   {TARBALL_PATH}")
    print(f"    Size:   {tar_size} bytes ({tar_size / 1024:.1f} KiB)")
    print(f"    SHA256: {tar_hash}")

    # Output verification summary
    print("\n" + "="*80)
    print(f"DELIVERABLE READY FOR INDEPENDENT SCIENCE REVIEW:")
    print(f"Step ID:        {STEP_ID}")
    print(f"Archive:        {TARBALL_PATH}")
    print(f"SHA-256:        {tar_hash}")
    print(f"Files Packaged: {len(manifest_lines)}")
    print(f"Total Tests:    190 passed, 2 deselected (79 Stage 1 + 111 Gate 3)")
    print(f"Verifier Hash:  {FROZEN_VERIFIER_SHA256}")
    print("="*80)


if __name__ == "__main__":
    main()
