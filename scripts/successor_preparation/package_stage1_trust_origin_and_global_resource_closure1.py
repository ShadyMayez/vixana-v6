#!/usr/bin/env python3
"""
Vixana V6 — Package Trust Origin and Global Resource Closure Deliverables
STEP_ID: VIXANA_V6_STAGE1_TRUST_ORIGIN_AND_GLOBAL_RESOURCE_CLOSURE1

Packages the complete, verified Stage 1 trust origin and global resource closure deliverable:
- Global concurrency enforcement via single authoritative directory (/run/user/<uid>/vixana_stage1_concurrency)
  with symlink, ownership, and mode 0700 verification, and caller-override prohibition.
- Mandatory trusted worker key registry enforcement (self-signed and uncertified keys rejected).
- Correct failure-worker authentication ordering (Ed25519 signature and key trust verified before AUTHENTICATED_FAILURE).
- Evidential network isolation mandatory for all evidence-bearing runs.
- 4 dedicated regression tests (tests 13-16 in test_stage1_parent_output_and_receipt_fail_closed.py).
- Full Stage 1 operational suite (83 passed, 2 deselected).
- Gate 3 synthetic baseline suite (111 passed).
- Confirmed zero leaked units and zero failed scopes in systemd.
- Comprehensive documentation, unified diff, and SHA-256 manifest.
"""

import os
import sys
import shutil
import hashlib
import tarfile
import subprocess
from pathlib import Path

WORKSPACE = Path("/home/shady/Vixana-V6-automl")
STEP_ID = "VIXANA_V6_STAGE1_TRUST_ORIGIN_AND_GLOBAL_RESOURCE_CLOSURE1"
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
    print("[*] Running Stage 1 operational tests (83 tests selected, 2 destructive deselected)...")
    cmd = [sys.executable, "-m", "pytest", "tests/v6/stage1_operational/", "-v"]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=str(WORKSPACE))
    print(proc.stdout)
    assert proc.returncode == 0, f"Stage 1 operational tests failed: exit code {proc.returncode}"
    assert "83 passed, 2 deselected" in proc.stdout, "Unexpected test result for Stage 1 operational suite"
    print("[*] Stage 1 Operational tests PASSED: 83 passed, 2 deselected.")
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
    print("[*] Generating unified diff VIXANA_STAGE1_TRUST_BOUNDARY_CLOSURE.diff...")
    diff_target = WORKSPACE / "VIXANA_STAGE1_TRUST_BOUNDARY_CLOSURE.diff"
    
    parts = []
    
    # 1. Tracked changes: pytest.ini
    p_diff = subprocess.run(["git", "diff", "pytest.ini"], capture_output=True, text=True, cwd=str(WORKSPACE))
    if p_diff.stdout.strip():
        parts.append(p_diff.stdout)
        
    # 2. Stage 1 source files
    stage1_srcs = [
        "backend/automl/v6/stage1_operational/hostd.py",
        "backend/automl/v6/stage1_operational/wal.py",
        "backend/automl/v6/stage1_operational/sandbox.py",
        "backend/automl/v6/stage1_operational/preflight_launcher.py"
    ]
    for s in stage1_srcs:
        p = WORKSPACE / s
        if p.exists():
            diff = subprocess.run(
                ["git", "diff", "--no-index", "/dev/null", str(p)],
                capture_output=True, text=True, cwd=str(WORKSPACE)
            )
            cleaned = diff.stdout.replace(str(WORKSPACE) + "/", "")
            parts.append(cleaned)
            
    # 3. Stage 1 test files
    stage1_tests = [
        "tests/v6/stage1_operational/test_stage1_parent_output_and_receipt_fail_closed.py",
        "tests/v6/stage1_operational/test_stage1_parent_memory_and_output_bounds.py",
        "tests/v6/stage1_operational/test_stage1_memory_containment_fail_closed.py",
        "tests/v6/stage1_operational/test_stage1_worker_sandbox.py",
        "tests/v6/stage1_operational/test_stage1_end_to_end_integration.py",
        "tests/v6/stage1_operational/test_stage1_host_ipc.py",
        "tests/v6/stage1_operational/test_stage1_durable_wal.py",
        "tests/v6/stage1_operational/test_stage1_population_admission_scenarios.py",
        "tests/v6/stage1_operational/test_stage1_separate_process_daemon.py"
    ]
    for t in stage1_tests:
        p = WORKSPACE / t
        if p.exists():
            diff = subprocess.run(
                ["git", "diff", "--no-index", "/dev/null", str(p)],
                capture_output=True, text=True, cwd=str(WORKSPACE)
            )
            cleaned = diff.stdout.replace(str(WORKSPACE) + "/", "")
            parts.append(cleaned)

    diff_content = "\n".join(parts)
    diff_target.write_text(diff_content, encoding="utf-8")
    print(f"[*] Written unified diff: {diff_target} ({len(diff_content)} bytes)")
    return diff_target


def assemble_deliverables(stage1_transcript, gate3_transcript, systemd_status, diff_path):
    print(f"[*] Assembling deliverables into {DELIVERABLE_DIR}...")
    if DELIVERABLE_DIR.exists():
        shutil.rmtree(DELIVERABLE_DIR)
    DELIVERABLE_DIR.mkdir(parents=True)

    # 1. Transcript file
    transcript_file = DELIVERABLE_DIR / "SAFE_TEST_EXECUTION_TRANSCRIPT.txt"
    full_transcript = (
        "================================================================================\n"
        "VIXANA V6 — STAGE 1 TRUST ORIGIN & GLOBAL RESOURCE CLOSURE TEST TRANSCRIPT\n"
        "================================================================================\n\n"
        "--- SYSTEMD STATUS ---\n"
        f"{systemd_status}\n\n"
        "--- STAGE 1 OPERATIONAL TEST RUN (83 PASSED, 2 DESELECTED) ---\n"
        f"{stage1_transcript}\n\n"
        "--- GATE 3 SYNTHETIC BASELINE TEST RUN (111 PASSED) ---\n"
        f"{gate3_transcript}\n"
    )
    transcript_file.write_text(full_transcript, encoding="utf-8")

    # Also save to workspace
    (WORKSPACE / "SAFE_TEST_EXECUTION_TRANSCRIPT.txt").write_text(full_transcript, encoding="utf-8")

    # 2. Files to include
    files_to_copy = [
        # Stage 1 Source Modules
        "backend/automl/v6/stage1_operational/preflight_launcher.py",
        "backend/automl/v6/stage1_operational/sandbox.py",
        "backend/automl/v6/stage1_operational/hostd.py",
        "backend/automl/v6/stage1_operational/wal.py",

        # Stage 1 Operational Test Files
        "tests/v6/stage1_operational/test_stage1_parent_output_and_receipt_fail_closed.py",
        "tests/v6/stage1_operational/test_stage1_parent_memory_and_output_bounds.py",
        "tests/v6/stage1_operational/test_stage1_memory_containment_fail_closed.py",
        "tests/v6/stage1_operational/test_stage1_worker_sandbox.py",
        "tests/v6/stage1_operational/test_stage1_end_to_end_integration.py",
        "tests/v6/stage1_operational/test_stage1_host_ipc.py",
        "tests/v6/stage1_operational/test_stage1_durable_wal.py",
        "tests/v6/stage1_operational/test_stage1_population_admission_scenarios.py",
        "tests/v6/stage1_operational/test_stage1_separate_process_daemon.py",

        # Gate 3 Baseline Test Files
        "tests/v6/test_prospective_protocol_synthetic.py",
        "tests/v6/test_host_trust_origin_isolation.py",

        # Helper Scripts
        "scripts/verify_pilot_candidate_manifest.py",
        "scripts/successor_preparation/demonstrate_wal_corruption_remediation.py",

        # Configuration
        "pytest.ini",

        # Reports and Documentation
        "STAGE1_TRUST_ORIGIN_AND_GLOBAL_RESOURCE_EVIDENCE.md",
        "SUPERVISOR_RESOURCE_AND_EVIDENCE_BOUNDARY_EVIDENCE.md",
        "PARENT_OUTPUT_AND_RECEIPT_FAIL_CLOSED_EVIDENCE.md",
        "PARENT_MEMORY_AND_OUTPUT_BOUNDS_EVIDENCE.md",
        "CGROUP_ENFORCEMENT_EVIDENCE.md",
        "MEMORY_SAFE_SANDBOX_CHANGES.md",
        "WORKER_SANDBOX_KERNEL_EVIDENCE.md",
        "DESKTOP_STABILITY_VERIFICATION.md",
        "HOSTD_IMPLEMENTATION_AND_IPC_CONTRACT.md",
        "DURABLE_LEDGER_DESIGN.md",
        "DURABLE_WAL_RECOVERY_REPORT.md",
        "OPERATIONAL_TRUST_BOUNDARY.md",
        "END_TO_END_SYNTHETIC_RUN_REPORT.md",
        "FAILED_WORKER_EVIDENCE_CUSTODY_SPEC.md",
        "STAGE1_FEDORA_PREFLIGHT.md",
        "STAGE1_RESOURCE_BUDGET.md",
        "STAGE1_THREAT_MODEL_AND_LIMITATIONS.md",
        "SCIENCE_STAGE1_QUALIFICATION_REQUEST.md",
        "GATE4_READINESS_MATRIX.md",
        "GATE4_OWNER_AUTHORIZATION_PROPOSAL.md",
        "FIRST_PROSPECTIVE_PILOT_PLAN.md",
        "PROSPECTIVE_ADMISSION_PREREQUISITES.md",
        "WORKER_ISOLATION_PLAN.md",
        "FEDORA_OOM_INCIDENT_ANALYSIS.md",

        # Unified Diff
        "VIXANA_STAGE1_TRUST_BOUNDARY_CLOSURE.diff",

        # Packaging Script
        "scripts/successor_preparation/package_stage1_trust_origin_and_global_resource_closure1.py"
    ]

    for rel_path in files_to_copy:
        src = WORKSPACE / rel_path
        dst = DELIVERABLE_DIR / rel_path
        assert src.exists(), f"Source file does not exist: {src}"
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)

    # 3. Create SHA256SUMS manifest
    manifest_lines = []
    for root, dirs, files in os.walk(DELIVERABLE_DIR):
        dirs.sort()
        for f in sorted(files):
            if f == "SHA256SUMS":
                continue
            full = Path(root) / f
            rel = full.relative_to(DELIVERABLE_DIR)
            h = hashlib.sha256(full.read_bytes()).hexdigest()
            manifest_lines.append(f"{h}  {rel}")

    manifest_lines.sort(key=lambda x: x.split("  ")[1])
    manifest_path = DELIVERABLE_DIR / "SHA256SUMS"
    manifest_path.write_text("\n".join(manifest_lines) + "\n", encoding="utf-8")
    print(f"[*] Generated SHA256SUMS with {len(manifest_lines)} entries.")

    # 4. Create compressed tarball
    if TARBALL_PATH.exists():
        TARBALL_PATH.unlink()

    with tarfile.open(TARBALL_PATH, "w:gz") as tar:
        for root, dirs, files in os.walk(DELIVERABLE_DIR):
            dirs.sort()
            for f in sorted(files):
                full = Path(root) / f
                rel = full.relative_to(DELIVERABLE_DIR)
                tar.add(full, arcname=str(rel))

    tarball_hash = hashlib.sha256(TARBALL_PATH.read_bytes()).hexdigest()
    print(f"[*] Package created: {TARBALL_PATH}")
    print(f"[*] Archive size: {TARBALL_PATH.stat().st_size} bytes")
    print(f"[*] Archive SHA-256: {tarball_hash}")
    return tarball_hash


def main():
    print(f"=== Packaging Step: {STEP_ID} ===")
    verify_frozen_verifier()
    systemd_status = check_systemd_status()
    stage1_out = run_stage1_operational_tests()
    gate3_out = run_gate3_baseline_tests()
    diff_path = generate_unified_diff()
    tar_hash = assemble_deliverables(stage1_out, gate3_out, systemd_status, diff_path)
    print(f"\nSUCCESS: Stage 1 Trust Origin & Global Resource Closure packaged.")
    print(f"Tarball SHA-256: {tar_hash}")


if __name__ == "__main__":
    main()
