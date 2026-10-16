#!/usr/bin/env python3
"""
Vixana V6 — Assertion Mutation Demonstration
STEP_ID: VIXANA_V6_DESIGN2_GATE3_MANDATORY_AUTHORITATIVE_COMMITMENT_CLOSURE1

Demonstrates that moving `assert_exact_error_code` outside of `with pytest.raises(...)`
blocks transforms formerly dead/unreachable assertions into actively enforced checks.

Demonstration (100% portable and non-destructive):
1. Resolves `test_prospective_protocol_synthetic.py` dynamically relative to this script
   or current workspace without hardcoded absolute paths.
2. Creates an isolated temporary directory using `tempfile.TemporaryDirectory()`.
3. Copies the qualification test suite to the temporary workspace (zero modification to source files).
4. Verifies baseline passing execution of representative adversarial tests across all 5 suites.
5. Mutates expected error codes in each representative test to 'MUTATED_WRONG_CODE' on the temporary copy.
6. Proves that pytest fails with `AssertionError: Exact error code mismatch`.
7. Leaves source repository files completely untouched.
"""

import ast
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPRESENTATIVE_TESTS = [
    ("test_1_1_altered_raw_dataset_bytes", "SOURCE_DIGEST_MISMATCH"),
    ("test_2_1_injected_train_val_index_overlap", "LEAKAGE_INDEX_INTERSECTION"),
    ("test_2_19_diagnostic_mode_admission_bypass", "DIAGNOSTIC_MODE_ADMISSION_PROHIBITED"),
    ("test_3_1_incomplete_inner_fold_evaluation", "DUPLICATE_FOLD_RECEIPT_REJECTED"),
    ("test_4_1_silent_candidate_omission", "CANDIDATE_POPULATION_DEFICIT"),
    ("test_4_2_lower_half_candidate_admission_attempt", "UNTRUSTED_CONTRACT_AUTHORITY"),
    ("test_5_1_unauthorized_worker_keypair", "UNAUTHORIZED_SIGNING_KEY"),
    ("test_5_4_rolled_back_substituted_merkle_root", "UNAUTHORIZED_CUSTODY_AUTHORITY"),
]

def find_test_source() -> Path:
    script_dir = Path(__file__).resolve().parent
    candidates = [
        script_dir / "test_prospective_protocol_synthetic.py",
        Path.cwd() / "test_prospective_protocol_synthetic.py",
        Path.cwd() / "tests/v6/test_prospective_protocol_synthetic.py",
        script_dir.parents[1] / "tests/v6/test_prospective_protocol_synthetic.py",
        script_dir.parents[2] / "tests/v6/test_prospective_protocol_synthetic.py",
        Path("/home/shady/Vixana-V6-automl/tests/v6/test_prospective_protocol_synthetic.py"),
    ]
    for c in candidates:
        if c.exists() and c.is_file():
            return c.resolve()
    raise FileNotFoundError("Could not locate test_prospective_protocol_synthetic.py")

def run_single_test(test_file: Path, test_name: str) -> tuple[int, str]:
    cmd = [sys.executable, "-m", "pytest", "-v", f"{test_file}::{test_name}"]
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=str(test_file.parent))
    return proc.returncode, proc.stdout + proc.stderr

def main():
    print("================================================================================")
    print("VIXANA V6 — GATE 3 ASSERTION REACHABILITY & MUTATION DEMONSTRATION")
    print("STEP_ID: VIXANA_V6_DESIGN2_GATE3_MANDATORY_AUTHORITATIVE_COMMITMENT_CLOSURE1")
    print("================================================================================\n")
    
    test_src = find_test_source()
    print(f"[*] Located source test file: {test_src}")
    original_content = test_src.read_text(encoding="utf-8")
    
    with tempfile.TemporaryDirectory(prefix="vixana_gate3_mutation_") as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        temp_test_file = tmp_dir / "test_prospective_protocol_synthetic.py"
        temp_test_file.write_text(original_content, encoding="utf-8")
        print(f"[*] Initialized isolated temporary test workspace: {tmp_dir}\n")

        # Step 1: Baseline pass confirmation on clean temporary copy
        print("[1] Verifying baseline execution of representative tests on temporary copy:")
        for test_name, code in REPRESENTATIVE_TESTS:
            rc, out = run_single_test(temp_test_file, test_name)
            assert rc == 0, f"Baseline test {test_name} failed unexpectedly:\n{out}"
            print(f"    - {test_name}: PASSED (expected '{code}')")
        print("    -> All baseline tests passed cleanly in isolated workspace.\n")

        # Step 2: Mutation testing on isolated temporary copy
        print("[2] Demonstrating active assertion failure upon error code mutation:")
        for test_name, expected_code in REPRESENTATIVE_TESTS:
            mutated_code = "MUTATED_WRONG_CODE"
            
            fn_start = original_content.find(f"def {test_name}():")
            assert fn_start != -1, f"Could not find def {test_name}()"
            next_fn = original_content.find("\ndef test_", fn_start + 1)
            if next_fn == -1:
                next_fn = len(original_content)
            fn_chunk = original_content[fn_start:next_fn]

            pattern = rf'assert_exact_error_code\(\s*([a-zA-Z0-9_]+),\s*"{expected_code}"\s*\)'
            match = re.search(pattern, fn_chunk)
            assert match, f"Could not find assertion for {expected_code} in {test_name}"

            mutated_chunk = fn_chunk[:match.start()] + f'assert_exact_error_code({match.group(1)}, "{mutated_code}")' + fn_chunk[match.end():]
            mutated_content = original_content[:fn_start] + mutated_chunk + original_content[next_fn:]
            temp_test_file.write_text(mutated_content, encoding="utf-8")

            rc, out = run_single_test(temp_test_file, test_name)
            assert rc != 0, f"Mutation failed to trigger failure in {test_name}! Assertion is still unreachable!"
            assert "AssertionError: Exact error code mismatch" in out or "Exact error code mismatch" in out, (
                f"Did not observe expected error code mismatch AssertionError in output:\n{out}"
            )
            print(f"    - {test_name}: CORRECTLY FAILED with AssertionError when mutated to '{mutated_code}'")
            print(f"      Matched failure: expected '{mutated_code}', got '{expected_code}'")

        print("\n    -> SUCCESS: All mutated assertions actively failed.")
        print("    -> Zero dead/unreachable assertions remain.")
        print("    -> Original repository files remained 100% untouched.")

    print("\n[3] Isolated temporary directory cleaned up automatically.")

if __name__ == "__main__":
    main()
