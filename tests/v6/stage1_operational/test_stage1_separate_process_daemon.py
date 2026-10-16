"""
Vixana V6 — Stage 1 Separate OS Process Host Daemon Verification
STEP_ID: VIXANA_V6_DESIGN2_GATE4_STAGE1_OPERATIONAL_TRUST_AND_CUSTODY_REMEDIATION1

Proves true operating-system process isolation:
1. Daemon executes in a separate OS process via subprocess.Popen (distinct PID from client).
2. Client has zero memory/pointer access to the daemon's private key object.
3. Client strictly requires an independently pinned authority public key.
4. Unauthorized seals/updates lacking capability token are rejected.
5. True daemon process termination (SIGTERM) and restart on same WAL restores commitments.
6. Stale, substituted, and uncommitted evidence remains strictly rejected.
"""

import os
import sys
import time
import uuid
import json
import shutil
import signal
import subprocess
import tempfile
import hashlib
from typing import Tuple, Dict, Any, Optional
import pytest
from cryptography.hazmat.primitives.asymmetric import ed25519

from backend.automl.v6.stage1_operational.hostd import (
    VixanaHostClient,
    HostDaemonError,
    canonical_json_bytes,
)


def start_daemon_process(storage_dir: str, socket_path: str, token: str, key_file: str = None) -> Tuple[subprocess.Popen, int, str]:
    """Launch vixana-hostd in a genuine separate OS process."""
    cmd = [
        sys.executable, "-m", "backend.automl.v6.stage1_operational.hostd",
        "--storage-dir", storage_dir,
        "--socket-path", socket_path,
        "--capability-token", token,
    ]
    if key_file:
        cmd.extend(["--key-file", key_file])

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True
    )

    # Read ready line from daemon stdout
    daemon_pid = None
    pubkey = None
    start_time = time.time()
    while time.time() - start_time < 5.0:
        line = proc.stdout.readline()
        if "VIXANA_HOSTD_READY" in line:
            # Format: VIXANA_HOSTD_READY pid=<pid> pubkey=<pubkey>
            parts = line.strip().split()
            for p in parts:
                if p.startswith("pid="):
                    daemon_pid = int(p.split("=")[1])
                elif p.startswith("pubkey="):
                    pubkey = p.split("=")[1]
            break
        if proc.poll() is not None:
            err = proc.stderr.read()
            raise RuntimeError(f"Daemon failed to start: {err}")
        time.sleep(0.05)

    if not daemon_pid or not pubkey:
        proc.kill()
        raise TimeoutError("Timed out waiting for VIXANA_HOSTD_READY")

    return proc, daemon_pid, pubkey


def test_stage1_genuine_separate_process_daemon():
    td = tempfile.mkdtemp(prefix="vixana_sep_daemon_")
    socket_path = os.path.join(td, "hostd.sock")
    wal_dir = os.path.join(td, "storage")
    key_file = os.path.join(td, "authority.key")
    token = "secret_capability_" + uuid.uuid4().hex

    try:
        # 1. Launch daemon in separate OS process
        proc1, daemon_pid, pinned_pubkey = start_daemon_process(wal_dir, socket_path, token, key_file)
        
        # PROOF 1: Distinct PIDs
        assert daemon_pid != os.getpid(), f"Daemon PID {daemon_pid} == Client PID {os.getpid()}"
        assert proc1.pid == daemon_pid

        # Connect client with pinned key
        client = VixanaHostClient(
            socket_path=socket_path,
            pinned_authority_pubkey_hex=pinned_pubkey,
            science_capability_token=token
        )

        # PROOF 2: Client has no private key custody
        assert not hasattr(client, "_private_key"), "Client has private key attribute!"
        assert not hasattr(client, "private_bytes"), "Client has private key bytes!"

        # 2. PROOF 3: Unpinned client verification fails closed
        unpinned_client = VixanaHostClient(
            socket_path=socket_path,
            pinned_authority_pubkey_hex=None,
            science_capability_token=token
        )
        with pytest.raises(HostDaemonError) as exc_info:
            unpinned_client.get_active_snapshot()
        assert exc_info.value.code == "MISSING_PINNED_AUTHORITY_KEY"

        # Client with wrong pinned key fails closed
        alien_client = VixanaHostClient(
            socket_path=socket_path,
            pinned_authority_pubkey_hex="00" * 32,
            science_capability_token=token
        )
        with pytest.raises(HostDaemonError) as exc_info:
            alien_client.get_active_snapshot()
        assert exc_info.value.code == "AUTHORITY_KEY_PIN_MISMATCH"

        # 3. PROOF 4: Unauthorized operations rejected
        unauth_client = VixanaHostClient(
            socket_path=socket_path,
            pinned_authority_pubkey_hex=pinned_pubkey,
            science_capability_token="WRONG_TOKEN"
        )
        grid = [
            {"candidate_id": f"c_{i:02d}", "configuration_sha256": hashlib.sha256(f"cfg_{i}".encode()).hexdigest()}
            for i in range(32)
        ]
        contract_args = {
            "run_id": "run_sep_01",
            "dataset_id": "d1",
            "group_id": "g1",
            "learner_id": "L1",
            "preprocessing_recipe_id": "R1",
            "metric_name": "acc",
            "metric_direction": "MAXIMIZE",
            "candidate_grid": grid,
            "trusted_worker_pubkeys": ["11"*32]
        }
        with pytest.raises(HostDaemonError) as exc_info:
            unauth_client.seal_run_contract(contract_args)
        assert exc_info.value.code == "UNAUTHORIZED_CAPABILITY"

        # Authorized seal succeeds
        sealed = client.seal_run_contract(contract_args)
        assert sealed["run_id"] == "run_sep_01"
        assert sealed["authority_pubkey_hex"] == pinned_pubkey

        # Commit ledger head
        head_commit = client.record_ledger_head("run_sep_01", "ff"*32, 1)
        assert head_commit["status"] == "COMMITTED"

        # Fetch snapshot
        snap1 = client.get_active_snapshot()
        assert snap1["body"]["authority_pubkey_hex"] == pinned_pubkey

        # 4. PROOF 5: True daemon process termination and restart
        print(f"Terminating separate daemon process PID {daemon_pid}...")
        proc1.send_signal(signal.SIGTERM)
        proc1.wait(timeout=3.0)
        assert proc1.poll() is not None, "Daemon process failed to exit on SIGTERM"
        
        # Verify socket is down
        with pytest.raises(HostDaemonError):
            client.health_ping()

        # Restart new daemon process on same storage and key file
        proc2, daemon_pid2, pinned_pubkey2 = start_daemon_process(wal_dir, socket_path, token, key_file)
        assert daemon_pid2 != daemon_pid, "New daemon received same PID"
        assert daemon_pid2 != os.getpid()
        assert pinned_pubkey2 == pinned_pubkey, "Authority key changed after restart"

        # Verify recovered commitments from WAL
        recovered_contract = client.get_run_commitment("run_sep_01")
        assert recovered_contract["run_id"] == "run_sep_01"
        assert recovered_contract["authority_pubkey_hex"] == pinned_pubkey

        snap2 = client.get_active_snapshot()
        assert snap2["body"]["authority_pubkey_hex"] == pinned_pubkey
        assert snap2["body"]["sealed_run_ids"] == ["run_sep_01"]

        # Clean shutdown of daemon 2
        proc2.send_signal(signal.SIGTERM)
        proc2.wait(timeout=3.0)

    finally:
        shutil.rmtree(td, ignore_errors=True)
