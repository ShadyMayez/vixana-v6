#!/usr/bin/env python3
"""
Vixana V6 — Demonstrator of WAL Silent Rollback Vulnerability & Remediation
STEP_ID: VIXANA_V6_DESIGN2_GATE4_STAGE1_OPERATIONAL_TRUST_AND_CUSTODY_REMEDIATION1

Demonstrates:
1. Two valid transactions sealed and synchronized to active.wal (seq 1 and seq 2).
2. A single byte in the complete final transaction is mutated.
3. Repaired DurableWAL detects CRC32 mismatch on complete final frame and raises
   WALCorruptionError (FAIL CLOSED), preventing silent rollback from seq 2 to 1.
"""

import os
import sys
import tempfile
import shutil
from pathlib import Path

# Add project root to path
WORKSPACE = Path("/home/shady/Vixana-V6-automl")
sys.path.insert(0, str(WORKSPACE))

from backend.automl.v6.stage1_operational.wal import (
    DurableWAL,
    WALCorruptionError,
    RECORD_TYPE_SEAL,
    RECORD_TYPE_LEDGER_HEAD,
)

def run_demonstration():
    print("=" * 80)
    print("VIXANA V6 — WAL CORRUPTION DETECTION REPRODUCIBLE DEMONSTRATION")
    print("=" * 80)

    td = tempfile.mkdtemp(prefix="vixana_wal_demo_")
    wal_path = os.path.join(td, "active.wal")

    try:
        # Step 1: Create WAL and append two acknowledged records
        print("\n[*] Step 1: Initializing WAL and appending two synchronized transactions...")
        wal = DurableWAL(td)
        rec1 = wal.append(RECORD_TYPE_SEAL, b'{"run_id": "run_demo_01", "action": "SEAL"}')
        print(f"    - Record 1 appended: seq={rec1.seq}, type=SEAL")
        rec2 = wal.append(RECORD_TYPE_LEDGER_HEAD, b'{"run_id": "run_demo_01", "seq": 1, "head": "abc"}')
        print(f"    - Record 2 appended: seq={rec2.seq}, type=LEDGER_HEAD")
        wal.close()

        orig_size = os.path.getsize(wal_path)
        print(f"    - WAL closed. File size: {orig_size} bytes. Both transactions flushed to disk.")

        # Step 2: Inject single-byte mutation into the complete final record
        print("\n[*] Step 2: Injecting single-byte corruption into complete final record (seq 2)...")
        with open(wal_path, "r+b") as f:
            f.seek(orig_size - 8)
            byte_val = f.read(1)[0]
            f.seek(orig_size - 8)
            f.write(bytes([byte_val ^ 0xFF]))
        print(f"    - Byte at offset {orig_size - 8} flipped from 0x{byte_val:02x} to 0x{byte_val ^ 0xFF:02x}.")

        # Step 3: Attempt recovery with repaired DurableWAL
        print("\n[*] Step 3: Attempting recovery with repaired DurableWAL...")
        try:
            DurableWAL(td)
            print("[-] FAIL: DurableWAL silently reopened! Silent rollback defect still present!")
            sys.exit(1)
        except WALCorruptionError as e:
            print(f"[+] SUCCESS: DurableWAL refused recovery and failed closed!")
            print(f"    Observed Exception: {e}")
            post_size = os.path.getsize(wal_path)
            assert post_size == orig_size, f"File size mutated from {orig_size} to {post_size}"
            print(f"    File size preserved: {post_size} bytes (zero silent truncation).")

        print("\n" + "=" * 80)
        print("DEMONSTRATION PASSED: Complete final record corruption is strictly FAIL CLOSED.")
        print("=" * 80)

    finally:
        shutil.rmtree(td, ignore_errors=True)

if __name__ == "__main__":
    run_demonstration()
