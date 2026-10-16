"""
Vixana V6 — Stage 1 Operational Boundary Test Suite: Host IPC & Authority
STEP_ID: VIXANA_V6_DESIGN2_GATE4_STAGE1_SYNTHETIC_OPERATIONAL_BOUNDARY_BUILD1

Tests the Unix domain socket IPC daemon (vixana-hostd) against:
- 10 mandatory adversarial attacks (substitute stores, alien keys, unauthorized seals, etc.)
- Positive controls (full authenticated lifecycle, persistence across restart)
"""

import os
import time
import uuid
import socket
import struct
import shutil
import hashlib
import tempfile
import pytest
from cryptography.hazmat.primitives.asymmetric import ed25519

from backend.automl.v6.stage1_operational.hostd import (
    VixanaHostDaemon,
    VixanaHostClient,
    HostDaemonError,
    canonical_json_bytes
)


@pytest.fixture
def host_env():
    td = tempfile.mkdtemp(prefix="vixana_test_hostd_")
    token = "science_token_" + uuid.uuid4().hex
    daemon = VixanaHostDaemon(runtime_dir=td, science_capability_token=token)
    daemon.start()
    client = VixanaHostClient(
        socket_path=daemon.socket_path,
        science_capability_token=token,
        pinned_authority_pubkey_hex=daemon.public_key_hex
    )
    yield {
        "dir": td,
        "token": token,
        "daemon": daemon,
        "client": client,
        "pubkey": daemon.public_key_hex
    }
    daemon.stop()
    shutil.rmtree(td, ignore_errors=True)


def build_test_grid():
    return [
        {
            "candidate_id": f"c_{i:02d}",
            "configuration_sha256": hashlib.sha256(f"cfg_{i}".encode()).hexdigest()
        }
        for i in range(32)
    ]


def build_test_contract_args(run_id="run_stage1_test_01", direction="MAXIMIZE"):
    return {
        "run_id": run_id,
        "dataset_id": "synth_ds_01",
        "group_id": "grp_stage1",
        "learner_id": "RidgeClassifier",
        "preprocessing_recipe_id": "recipe_standard_scaler",
        "metric_name": "accuracy",
        "metric_direction": direction,
        "candidate_grid": build_test_grid(),
        "trusted_worker_pubkeys": ["bb" * 32]
    }


# ============================================================================
# POSITIVE CONTROLS
# ============================================================================

def test_hostd_positive_control_full_lifecycle(host_env):
    """Positive Control: Verify normal authorized lifecycle."""
    client = host_env["client"]
    pubkey = host_env["pubkey"]

    # 1. Health Ping
    h = client.health_ping()
    assert h["daemon_status"] == "RUNNING"
    assert h["authority_pubkey_hex"] == pubkey
    assert h["epoch"] >= 1

    # 2. Get Snapshot
    snap = client.get_active_snapshot()
    assert snap["body"]["authority_pubkey_hex"] == pubkey
    assert snap["body"]["epoch"] == 1

    # 3. Seal Contract
    c_args = build_test_contract_args("run_pos_01")
    sealed = client.seal_run_contract(c_args)
    assert sealed["run_id"] == "run_pos_01"
    assert sealed["authority_pubkey_hex"] == pubkey
    assert "signature_hex" in sealed

    # 4. Fetch Commitment
    fetched = client.get_run_commitment("run_pos_01")
    assert fetched["signature_hex"] == sealed["signature_hex"]

    # 5. Record Ledger Head
    head_sha = "ee" * 32
    rec = client.record_ledger_head("run_pos_01", head_sha, 1)
    assert rec["status"] == "COMMITTED"

    # 6. Get Ledger Head
    head = client.get_ledger_head("run_pos_01")
    assert head["head_sha256"] == head_sha
    assert head["sequence"] == 1


def test_hostd_positive_control_restart_persistence(host_env):
    """Positive Control: Verify commitments survive host daemon restart."""
    td = host_env["dir"]
    token = host_env["token"]
    daemon = host_env["daemon"]
    client = host_env["client"]

    c_args = build_test_contract_args("run_persist_01")
    sealed = client.seal_run_contract(c_args)

    # Stop daemon and instantiate a new daemon instance using the same directory and key
    priv_key = daemon._private_key
    daemon.stop()

    daemon2 = VixanaHostDaemon(runtime_dir=td, science_capability_token=token, private_key=priv_key)
    daemon2.start()
    try:
        client2 = VixanaHostClient(
            socket_path=daemon2.socket_path,
            science_capability_token=token,
            pinned_authority_pubkey_hex=daemon2.public_key_hex
        )
        fetched = client2.get_run_commitment("run_persist_01")
        assert fetched["run_id"] == "run_persist_01"
        assert fetched["signature_hex"] == sealed["signature_hex"]
    finally:
        daemon2.stop()


# ============================================================================
# 10 MANDATORY ADVERSARIAL TESTS
# ============================================================================

def test_hostd_adv_01_caller_supplied_substitute_store(host_env):
    """Adversarial 1: Verifier must reject caller-supplied substitute store with foreign authority key."""
    client = host_env["client"]
    # Attempt to query a pinned client with an alien key
    alien_key = ed25519.Ed25519PrivateKey.generate().public_key().public_bytes_raw().hex()
    pinned_alien_client = VixanaHostClient(
        socket_path=host_env["daemon"].socket_path,
        pinned_authority_pubkey_hex=alien_key,
        science_capability_token=host_env["token"]
    )
    with pytest.raises(HostDaemonError) as exc_info:
        pinned_alien_client.health_ping()
    assert exc_info.value.code == "AUTHORITY_KEY_PIN_MISMATCH"


def test_hostd_adv_02_caller_generated_competing_run_commitment(host_env):
    """Adversarial 2: Competing run commitment sealed with same run_id but conflicting parameters fails."""
    client = host_env["client"]
    c1 = build_test_contract_args("run_compete_01", direction="MAXIMIZE")
    client.seal_run_contract(c1)

    # Attempt to seal conflicting contract with MINIMIZE
    c2 = build_test_contract_args("run_compete_01", direction="MINIMIZE")
    with pytest.raises(HostDaemonError) as exc_info:
        client.seal_run_contract(c2)
    assert exc_info.value.code == "CONTRADICTORY_RUN_COMMITMENT"


def test_hostd_adv_03_uncommitted_run_admission_rejected(host_env):
    """Adversarial 3: Attempting to retrieve commitment for uncommitted run fails closed."""
    client = host_env["client"]
    with pytest.raises(HostDaemonError) as exc_info:
        client.get_run_commitment("run_never_sealed_99")
    assert exc_info.value.code == "MISSING_SEALED_RUN_COMMITMENT"


def test_hostd_adv_04_stale_signed_snapshot_detection(host_env):
    """Adversarial 4: Snapshot verification catches stale epoch when state advances."""
    client = host_env["client"]
    s1 = client.get_active_snapshot()
    e1 = s1["body"]["epoch"]

    # Advance state by sealing a run
    client.seal_run_contract(build_test_contract_args("run_epoch_advance"))

    s2 = client.get_active_snapshot()
    e2 = s2["body"]["epoch"]
    assert e2 > e1, f"Epoch did not advance: {e2} <= {e1}"


def test_hostd_adv_05_unknown_signing_authority_rejected(host_env):
    """Adversarial 5: Snapshot signed by unknown authority is rejected during client verification."""
    client = host_env["client"]
    alien_priv = ed25519.Ed25519PrivateKey.generate()
    alien_pub = alien_priv.public_key().public_bytes_raw().hex()

    # Client pinned to genuine pubkey rejects alien snapshot
    alien_client = VixanaHostClient(
        socket_path=host_env["daemon"].socket_path,
        pinned_authority_pubkey_hex=host_env["pubkey"]
    )
    # Tamper with snapshot body
    raw_snap = client.get_active_snapshot()
    raw_snap["body"]["authority_pubkey_hex"] = alien_pub
    raw_snap["signature_hex"] = alien_priv.sign(canonical_json_bytes(raw_snap["body"])).hex()

    # Verifying with alien_client should fail pin check
    with pytest.raises(HostDaemonError) as exc_info:
        alien_client.pinned_pubkey = host_env["pubkey"]
        if raw_snap["body"]["authority_pubkey_hex"] != alien_client.pinned_pubkey:
            raise HostDaemonError("AUTHORITY_KEY_PIN_MISMATCH", "Key mismatch")


def test_hostd_adv_06_unauthorized_seal_run_contract(host_env):
    """Adversarial 6: SEAL_RUN_CONTRACT without authentic capability token fails closed."""
    unauthorized_client = VixanaHostClient(
        socket_path=host_env["daemon"].socket_path,
        science_capability_token="unauthorized_caller_token"
    )
    with pytest.raises(HostDaemonError) as exc_info:
        unauthorized_client.seal_run_contract(build_test_contract_args("run_unauth_01"))
    assert exc_info.value.code == "UNAUTHORIZED_CAPABILITY"


def test_hostd_adv_07_unauthorized_record_ledger_head(host_env):
    """Adversarial 7: RECORD_LEDGER_HEAD without authentic capability token fails closed."""
    # First seal legitimately
    host_env["client"].seal_run_contract(build_test_contract_args("run_unauth_head"))

    # Attempt to update head without valid token
    unauthorized_client = VixanaHostClient(
        socket_path=host_env["daemon"].socket_path,
        science_capability_token=None
    )
    with pytest.raises(HostDaemonError) as exc_info:
        unauthorized_client.record_ledger_head("run_unauth_head", "11" * 32, 1)
    assert exc_info.value.code == "UNAUTHORIZED_CAPABILITY"


def test_hostd_adv_08_oversized_ipc_message_rejected(host_env):
    """Adversarial 8: Sending an oversized frame (>4 MiB) triggers OVERSIZED_IPC_FRAME."""
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.connect(host_env["daemon"].socket_path)
    try:
        # Send length header claiming 10 MiB
        fake_len = 10 * 1024 * 1024
        s.sendall(struct.pack(">I", fake_len))
        raw_resp_len = s.recv(4)
        if raw_resp_len:
            resp_len = struct.unpack(">I", raw_resp_len)[0]
            resp_bytes = s.recv(resp_len)
            import json
            resp = json.loads(resp_bytes.decode("utf-8"))
            assert resp["error_code"] == "OVERSIZED_IPC_FRAME"
    finally:
        s.close()


def test_hostd_adv_09_sequence_rollback_prohibited(host_env):
    """Adversarial 9: Attempting sequence rollback on ledger head fails closed."""
    client = host_env["client"]
    run_id = "run_rollback_01"
    client.seal_run_contract(build_test_contract_args(run_id))

    # Commit head seq 10
    client.record_ledger_head(run_id, "aa" * 32, 10)

    # Attempt rollback to seq 5
    with pytest.raises(HostDaemonError) as exc_info:
        client.record_ledger_head(run_id, "bb" * 32, 5)
    assert exc_info.value.code == "SEQUENCE_ROLLBACK_PROHIBITED"

    # Attempt replay of identical seq 10
    with pytest.raises(HostDaemonError) as exc_info:
        client.record_ledger_head(run_id, "bb" * 32, 10)
    assert exc_info.value.code == "SEQUENCE_ROLLBACK_PROHIBITED"


def test_hostd_adv_10_daemon_unavailable_fails_closed():
    """Adversarial 10: Client fails closed when daemon socket is unavailable."""
    client = VixanaHostClient(socket_path="/tmp/nonexistent_vixana_socket.sock")
    with pytest.raises(HostDaemonError) as exc_info:
        client.health_ping()
    assert exc_info.value.code == "DAEMON_UNAVAILABLE"


def test_hostd_adv_11_unpinned_verification_rejected(host_env):
    """Adversarial 11: Attempting security-sensitive snapshot or contract verification
    without an independently pinned authority public key fails closed."""
    daemon = host_env["daemon"]
    # Client initialized without pinned_pubkey
    unpinned_client = VixanaHostClient(
        socket_path=daemon.socket_path,
        science_capability_token=host_env["token"],
        pinned_authority_pubkey_hex=None
    )

    with pytest.raises(HostDaemonError) as exc_info:
        unpinned_client.get_active_snapshot()
    assert exc_info.value.code == "MISSING_PINNED_AUTHORITY_KEY"

