"""
Vixana V6 — Stage 1 Mandatory Durable Precommitment Adversarial Test Suite
STEP_ID: VIXANA_V6_STAGE1_MANDATORY_DURABLE_PRECOMMITMENT_CLOSURE1

Adversarial tests verifying that SCIENCE_AUTHENTICATED strictly requires durable
Write-Ahead Log precommitment in vixana-hostd and cannot be bypassed:

1. host_client=None -> SCIENCE_AUTHENTICATED is impossible (downgrades to WORKER_SIGNATURE_VALID_SYNTHETIC).
2. Signed contract not recorded in WAL -> fails closed with UNCOMMITTED_RUN_ADMISSION_REJECTED.
3. Caller-controlled substitute host client -> fails closed with SUBSTITUTED_HOST_CLIENT_REJECTED.
4. Wrong run commitment -> fails closed with UNCOMMITTED_RUN_ADMISSION_REJECTED.
5. Host daemon unavailable -> fails closed with HOST_DAEMON_UNAVAILABLE.
6. Stale or rolled-back commitment -> fails closed with STALE_OR_UNCOMMITTED_SNAPSHOT_REJECTED.
7. Signed-but-uncommitted contract -> fails closed with UNCOMMITTED_RUN_ADMISSION_REJECTED.
8. Correct durable host commitment -> SUCCESS with SCIENCE_AUTHENTICATED (positive control).
9. Evidence admission through frozen Section 5.4 verifier -> quorum, median split, frozen hash verified.
10. Runtime host daemon termination -> fails closed at evidence admission (anti-bypass).
"""

import os
import sys
import json
import stat
import time
import shutil
import tempfile
import hashlib
import socket
import struct
import threading
import pytest
import rfc8785
from cryptography.hazmat.primitives.asymmetric import ed25519

from backend.automl.v6.stage1_operational.sandbox import (
    VixanaSandboxSupervisor,
    SandboxError,
    create_authenticated_receipt,
    create_host_sealed_run_contract
)
from backend.automl.v6.stage1_operational.hostd import (
    VixanaHostDaemon,
    VixanaHostClient,
    HostDaemonError
)


def run_stale_ipc_server(sock_path, auth_priv, auth_pub_hex, run_id, contract):
    """Run an authentic Unix domain socket IPC listener that returns a signed rolled-back snapshot."""
    if os.path.exists(sock_path):
        os.remove(sock_path)
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.bind(sock_path)
    os.chmod(sock_path, 0o600)
    s.listen(4)
    running = [True]

    def loop():
        while running[0]:
            try:
                s.settimeout(0.2)
                conn, _ = s.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                raw_len = conn.recv(4)
                if not raw_len or len(raw_len) < 4:
                    conn.close()
                    continue
                req_len = struct.unpack(">I", raw_len)[0]
                req = json.loads(conn.recv(req_len).decode("utf-8"))
                op = req.get("op")
                if op == "HEALTH_PING":
                    res = {"status": "OK", "result": {"daemon_status": "RUNNING", "authority_pubkey_hex": auth_pub_hex, "epoch": 1, "active_runs_count": 1}}
                elif op == "GET_RUN_COMMITMENT":
                    res = {"status": "OK", "result": contract}
                elif op == "GET_ACTIVE_SNAPSHOT":
                    snap_body = {
                        "version": "vixana-host-snapshot/v1",
                        "epoch": 0,  # Rolled-back / stale epoch 0
                        "authority_pubkey_hex": auth_pub_hex,
                        "sealed_run_ids": [run_id],
                        "ledger_head_sha256": {}
                    }
                    sig_hex = auth_priv.sign(rfc8785.dumps(snap_body)).hex()
                    res = {"status": "OK", "result": {"body": snap_body, "signature_hex": sig_hex}}
                else:
                    res = {"status": "ERROR", "error_code": "UNSUPPORTED_OP", "error_message": "Unsupported"}
                payload = json.dumps(res).encode("utf-8")
                conn.sendall(struct.pack(">I", len(payload)) + payload)
            finally:
                try:
                    conn.close()
                except Exception:
                    pass

    t = threading.Thread(target=loop, daemon=True)
    t.start()

    def stop():
        running[0] = False
        t.join(timeout=1.0)
        try:
            s.close()
        except Exception:
            pass
        if os.path.exists(sock_path):
            try:
                os.remove(sock_path)
            except Exception:
                pass

    return stop
from tests.v6.test_prospective_protocol_synthetic import (
    PopulationRankingVerifier,
    PopulationRankingError,
    HostTrustAnchor,
    HostStateStore,
    make_signed_candidate
)


@pytest.fixture
def precommit_env():
    td = tempfile.mkdtemp(prefix="vixana_adv_precommit_")
    auth_priv = ed25519.Ed25519PrivateKey.generate()
    auth_pub_hex = auth_priv.public_key().public_bytes_raw().hex()
    worker_priv = ed25519.Ed25519PrivateKey.generate()
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()

    daemon_dir = os.path.join(td, "daemon")
    token = "token_adv_precommit"
    daemon = VixanaHostDaemon(runtime_dir=daemon_dir, science_capability_token=token, private_key=auth_priv)
    daemon.start()

    client = VixanaHostClient(
        socket_path=daemon.socket_path,
        pinned_authority_pubkey_hex=auth_pub_hex,
        science_capability_token=token
    )

    yield {
        "dir": td,
        "auth_priv": auth_priv,
        "auth_pub_hex": auth_pub_hex,
        "worker_priv": worker_priv,
        "worker_pub_hex": worker_pub_hex,
        "daemon": daemon,
        "client": client,
        "token": token
    }

    try:
        daemon.stop()
    except Exception:
        pass
    shutil.rmtree(td, ignore_errors=True)


def create_simple_worker(td: str, worker_priv: ed25519.Ed25519PrivateKey, name: str = "w.py", status: str = "SUCCESS", metric: float = 0.95):
    priv_hex = worker_priv.private_bytes_raw().hex()
    metric_part = f"metric_value={metric}" if status == "SUCCESS" else "metric_value=None"
    code = f"""
import os, json
from backend.automl.v6.stage1_operational.sandbox import create_authenticated_receipt
from cryptography.hazmat.primitives.asymmetric import ed25519

priv = ed25519.Ed25519PrivateKey.from_private_bytes(bytes.fromhex("{priv_hex}"))
cid = os.environ["VIXANA_CANDIDATE_ID"]
run_id = os.environ["VIXANA_RUN_ID"]
receipt = create_authenticated_receipt(cid, run_id, priv, status="{status}", {metric_part})
with open(os.environ["VIXANA_OUTPUT_RECEIPT"], "w") as f:
    json.dump(receipt, f)
"""
    script_path = os.path.join(td, name)
    with open(script_path, "w", encoding="utf-8") as f:
        f.write(code)
    return script_path


# 1. host_client=None: Original Bypass Eliminated
def test_adv_01_host_client_none_cannot_produce_science_authenticated(precommit_env):
    """
    Test 1: When host_client=None, valid Ed25519 signature alone NEVER establishes durable precommitment.
    SCIENCE_AUTHENTICATED is impossible; supervisor downgrades to WORKER_SIGNATURE_VALID_SYNTHETIC.
    """
    env = precommit_env
    td = env["dir"]
    auth_priv = env["auth_priv"]
    auth_pub_hex = env["auth_pub_hex"]
    worker_priv = env["worker_priv"]
    worker_pub_hex = env["worker_pub_hex"]

    grid = [{"candidate_id": "c_00", "configuration_sha256": "0" * 64}]
    contract = create_host_sealed_run_contract(
        run_id="run_bypass_01",
        authority_priv=auth_priv,
        candidate_grid=grid,
        trusted_worker_pubkeys=[worker_pub_hex]
    )

    sup = VixanaSandboxSupervisor(
        base_runtime_dir=os.path.join(td, "sub_01"),
        network_isolated=True,
        pinned_authority_pubkey_hex=auth_pub_hex
    )
    # Binds with host_client=None (the exact original bypass path)
    sup.bind_authoritative_run_contract(contract, host_client=None)

    script = create_simple_worker(td, worker_priv, "w_01.py")
    res = sup.execute_worker("c_00", script, run_id="run_bypass_01")

    # Prove SCIENCE_AUTHENTICATED is strictly impossible
    assert res.process_success is True
    assert res.status == "SUCCESS"
    assert res.evidence_status == "WORKER_SIGNATURE_VALID_SYNTHETIC"
    assert res.evidence_status != "SCIENCE_AUTHENTICATED"
    assert res.is_evidence_authenticated is False
    assert res.is_worker_signature_valid is True

    # Demanding explicit Science custody fails closed immediately
    with pytest.raises(SandboxError) as exc_custody:
        sup.execute_worker("c_00", script, run_id="run_bypass_01", require_science_custody=True)
    assert exc_custody.value.code == "MISSING_DURABLE_HOST_PRECOMMITMENT"


# 2. Signed Contract Not Recorded in WAL
def test_adv_02_signed_contract_not_recorded_in_wal_fails_closed(precommit_env):
    """
    Test 2: A contract signed by the genuine authority key but not committed in host daemon WAL
    is rejected fail-closed with UNCOMMITTED_RUN_ADMISSION_REJECTED.
    """
    env = precommit_env
    td = env["dir"]
    auth_priv = env["auth_priv"]
    auth_pub_hex = env["auth_pub_hex"]
    client = env["client"]
    worker_pub_hex = env["worker_pub_hex"]

    grid = [{"candidate_id": "c_00", "configuration_sha256": "0" * 64}]
    uncommitted_contract = create_host_sealed_run_contract(
        run_id="run_uncommitted_wal",
        authority_priv=auth_priv,
        candidate_grid=grid,
        trusted_worker_pubkeys=[worker_pub_hex]
    )

    sup = VixanaSandboxSupervisor(
        base_runtime_dir=os.path.join(td, "sub_02"),
        network_isolated=True,
        pinned_authority_pubkey_hex=auth_pub_hex
    )
    with pytest.raises(SandboxError) as exc:
        sup.bind_authoritative_run_contract(uncommitted_contract, host_client=client)
    assert exc.value.code == "UNCOMMITTED_RUN_ADMISSION_REJECTED"
    assert sup._durable_precommitment_verified is False


# 3. Caller-Controlled Substitute Host Client
def test_adv_03_caller_controlled_substitute_host_client_rejected(precommit_env):
    """
    Test 3: Caller cannot supply a substitute host client with unpinned key, mismatched key,
    or substitute interface.
    """
    env = precommit_env
    td = env["dir"]
    auth_priv = env["auth_priv"]
    auth_pub_hex = env["auth_pub_hex"]
    client = env["client"]
    worker_pub_hex = env["worker_pub_hex"]

    grid = [{"candidate_id": f"c_{i:02d}", "configuration_sha256": f"{i:02d}" + "0"*62} for i in range(32)]
    contract = client.seal_run_contract({
        "run_id": "run_sub_client",
        "dataset_id": "synth_study_pilot",
        "group_id": "grp_stage1_pilot",
        "learner_id": "RidgeClassifier",
        "preprocessing_recipe_id": "recipe_standard_scaler",
        "metric_name": "accuracy",
        "metric_direction": "MAXIMIZE",
        "candidate_grid": grid,
        "trusted_worker_pubkeys": [worker_pub_hex]
    })

    sup = VixanaSandboxSupervisor(
        base_runtime_dir=os.path.join(td, "sub_03"),
        network_isolated=True,
        pinned_authority_pubkey_hex=auth_pub_hex
    )

    # Sub-case A: Client missing get_run_commitment interface
    class FakeStore:
        pinned_pubkey = auth_pub_hex
    with pytest.raises(SandboxError) as exc_iface:
        sup.bind_authoritative_run_contract(contract, host_client=FakeStore())
    assert exc_iface.value.code == "SUBSTITUTED_HOST_CLIENT_REJECTED"

    # Sub-case B: Client pinned key does not match supervisor pinned key
    attacker_priv = ed25519.Ed25519PrivateKey.generate()
    attacker_pub_hex = attacker_priv.public_key().public_bytes_raw().hex()
    substitute_client = VixanaHostClient(
        socket_path=env["daemon"].socket_path,
        pinned_authority_pubkey_hex=attacker_pub_hex,
        science_capability_token=env["token"]
    )
    with pytest.raises(SandboxError) as exc_pin:
        sup.bind_authoritative_run_contract(contract, host_client=substitute_client)
    assert exc_pin.value.code == "SUBSTITUTED_HOST_CLIENT_REJECTED"

    # Sub-case C: Client without any pinned authority key
    unpinned_client = VixanaHostClient(
        socket_path=env["daemon"].socket_path,
        pinned_authority_pubkey_hex=None,
        science_capability_token=env["token"]
    )
    with pytest.raises(SandboxError) as exc_unpinned:
        sup.bind_authoritative_run_contract(contract, host_client=unpinned_client)
    assert exc_unpinned.value.code == "SUBSTITUTED_HOST_CLIENT_REJECTED"

    # Sub-case D: Attempted runtime substitution of host_client in execute_worker
    sup.bind_authoritative_run_contract(contract, host_client=client)
    script = create_simple_worker(td, env["worker_priv"], "w_sub3.py")
    with pytest.raises(SandboxError) as exc_runtime_sub:
        sup.execute_worker("c_00", script, run_id="run_sub_client", host_client=substitute_client)
    assert exc_runtime_sub.value.code == "RUNTIME_KEY_REGISTRY_SUBSTITUTION_PROHIBITED"


# 4. Wrong Run Commitment
def test_adv_04_wrong_run_commitment_rejected(precommit_env):
    """
    Test 4: If the host daemon returns a commitment with mismatched parameters or candidate grid,
    the supervisor rejects binding with UNCOMMITTED_RUN_ADMISSION_REJECTED.
    """
    env = precommit_env
    td = env["dir"]
    auth_priv = env["auth_priv"]
    auth_pub_hex = env["auth_pub_hex"]
    client = env["client"]
    worker_pub_hex = env["worker_pub_hex"]

    grid = [{"candidate_id": f"c_{i:02d}", "configuration_sha256": f"{i:02d}" + "0"*62} for i in range(32)]
    client.seal_run_contract({
        "run_id": "run_wrong_grid",
        "dataset_id": "synth_study_pilot",
        "group_id": "grp_stage1_pilot",
        "learner_id": "RidgeClassifier",
        "preprocessing_recipe_id": "recipe_standard_scaler",
        "metric_name": "accuracy",
        "metric_direction": "MAXIMIZE",
        "candidate_grid": grid,
        "trusted_worker_pubkeys": [worker_pub_hex]
    })

    # Attacker presents contract with identical run_id but altered candidate grid
    tampered_grid = list(grid)
    tampered_grid[0] = {"candidate_id": "c_00", "configuration_sha256": "f" * 64}
    tampered_contract = create_host_sealed_run_contract(
        run_id="run_wrong_grid",
        authority_priv=auth_priv,
        candidate_grid=tampered_grid,
        trusted_worker_pubkeys=[worker_pub_hex]
    )

    sup = VixanaSandboxSupervisor(
        base_runtime_dir=os.path.join(td, "sub_04"),
        network_isolated=True,
        pinned_authority_pubkey_hex=auth_pub_hex
    )
    with pytest.raises(SandboxError) as exc:
        sup.bind_authoritative_run_contract(tampered_contract, host_client=client)
    assert exc.value.code == "UNCOMMITTED_RUN_ADMISSION_REJECTED"


# 5. Host Daemon Unavailable
def test_adv_05_host_daemon_unavailable_fails_closed(precommit_env):
    """
    Test 5: If the authoritative host daemon is not running or unreachable,
    binding fails closed with HOST_DAEMON_UNAVAILABLE.
    """
    env = precommit_env
    td = env["dir"]
    auth_priv = env["auth_priv"]
    auth_pub_hex = env["auth_pub_hex"]
    worker_pub_hex = env["worker_pub_hex"]

    dead_client = VixanaHostClient(
        socket_path=os.path.join(td, "nonexistent.sock"),
        pinned_authority_pubkey_hex=auth_pub_hex,
        science_capability_token="tok"
    )

    grid = [{"candidate_id": "c_00", "configuration_sha256": "0" * 64}]
    contract = create_host_sealed_run_contract(
        run_id="run_dead_daemon",
        authority_priv=auth_priv,
        candidate_grid=grid,
        trusted_worker_pubkeys=[worker_pub_hex]
    )

    sup = VixanaSandboxSupervisor(
        base_runtime_dir=os.path.join(td, "sub_05"),
        network_isolated=True,
        pinned_authority_pubkey_hex=auth_pub_hex
    )
    with pytest.raises(SandboxError) as exc:
        sup.bind_authoritative_run_contract(contract, host_client=dead_client)
    assert exc.value.code == "HOST_DAEMON_UNAVAILABLE"


# 6. Stale or Rolled-Back Commitment
def test_adv_06_stale_or_rolled_back_commitment_rejected(precommit_env):
    """
    Test 6: If active snapshot reveals a rolled-back epoch or missing run_id,
    binding fails closed with STALE_OR_UNCOMMITTED_SNAPSHOT_REJECTED.
    """
    env = precommit_env
    td = env["dir"]
    auth_priv = env["auth_priv"]
    auth_pub_hex = env["auth_pub_hex"]
    client = env["client"]
    worker_pub_hex = env["worker_pub_hex"]

    grid = [{"candidate_id": f"c_{i:02d}", "configuration_sha256": f"{i:02d}" + "0"*62} for i in range(32)]
    contract = client.seal_run_contract({
        "run_id": "run_stale_test",
        "dataset_id": "synth_study_pilot",
        "group_id": "grp_stage1_pilot",
        "learner_id": "RidgeClassifier",
        "preprocessing_recipe_id": "recipe_standard_scaler",
        "metric_name": "accuracy",
        "metric_direction": "MAXIMIZE",
        "candidate_grid": grid,
        "trusted_worker_pubkeys": [worker_pub_hex]
    })

    stale_sock = os.path.join(td, "stale_daemon.sock")
    stop_stale = run_stale_ipc_server(stale_sock, auth_priv, auth_pub_hex, "run_stale_test", contract)
    try:
        stale_client = VixanaHostClient(
            socket_path=stale_sock,
            pinned_authority_pubkey_hex=auth_pub_hex,
            science_capability_token=client.science_token
        )

        sup = VixanaSandboxSupervisor(
            base_runtime_dir=os.path.join(td, "sub_06"),
            network_isolated=True,
            pinned_authority_pubkey_hex=auth_pub_hex
        )
        with pytest.raises(SandboxError) as exc:
            sup.bind_authoritative_run_contract(contract, host_client=stale_client)
        assert exc.value.code == "STALE_OR_UNCOMMITTED_SNAPSHOT_REJECTED"
    finally:
        stop_stale()


# 7. Signed-But-Uncommitted Contract
def test_adv_07_signed_but_uncommitted_contract_rejected(precommit_env):
    """
    Test 7: Signed contract presented without prior sealing in host daemon WAL
    is rejected fail-closed.
    """
    env = precommit_env
    td = env["dir"]
    auth_priv = env["auth_priv"]
    auth_pub_hex = env["auth_pub_hex"]
    client = env["client"]
    worker_pub_hex = env["worker_pub_hex"]

    grid = [{"candidate_id": "c_00", "configuration_sha256": "0" * 64}]
    contract = create_host_sealed_run_contract(
        run_id="run_never_sealed",
        authority_priv=auth_priv,
        candidate_grid=grid,
        trusted_worker_pubkeys=[worker_pub_hex]
    )

    sup = VixanaSandboxSupervisor(
        base_runtime_dir=os.path.join(td, "sub_07"),
        network_isolated=True,
        pinned_authority_pubkey_hex=auth_pub_hex
    )
    with pytest.raises(SandboxError) as exc:
        sup.bind_authoritative_run_contract(contract, host_client=client)
    assert exc.value.code == "UNCOMMITTED_RUN_ADMISSION_REJECTED"


# 8. Correct Durable Host Commitment Positive Control
def test_adv_08_correct_durable_host_commitment_positive_control(precommit_env):
    """
    Test 8: Precommitted host contract sealed in WAL, verified by client and supervisor,
    yields genuine SCIENCE_AUTHENTICATED and mode 0400 locked receipt.
    """
    env = precommit_env
    td = env["dir"]
    auth_pub_hex = env["auth_pub_hex"]
    client = env["client"]
    worker_priv = env["worker_priv"]
    worker_pub_hex = env["worker_pub_hex"]

    grid = [{"candidate_id": "c_00", "configuration_sha256": "0" * 64}] + [
        {"candidate_id": f"c_{i:02d}", "configuration_sha256": f"{i:02d}" + "0"*62} for i in range(1, 32)
    ]
    contract = client.seal_run_contract({
        "run_id": "run_pos_control",
        "dataset_id": "synth_study_pilot",
        "group_id": "grp_stage1_pilot",
        "learner_id": "RidgeClassifier",
        "preprocessing_recipe_id": "recipe_standard_scaler",
        "metric_name": "accuracy",
        "metric_direction": "MAXIMIZE",
        "candidate_grid": grid,
        "trusted_worker_pubkeys": [worker_pub_hex]
    })

    sup = VixanaSandboxSupervisor(
        base_runtime_dir=os.path.join(td, "sub_08"),
        network_isolated=True,
        pinned_authority_pubkey_hex=auth_pub_hex
    )
    sup.bind_authoritative_run_contract(contract, host_client=client)

    script = create_simple_worker(td, worker_priv, "w_08.py")
    res = sup.execute_worker("c_00", script, run_id="run_pos_control")

    assert res.process_success is True
    assert res.status == "SUCCESS"
    assert res.evidence_status == "SCIENCE_AUTHENTICATED"
    assert res.is_evidence_authenticated is True
    assert res.is_worker_signature_valid is True
    assert res.locked_receipt_path is not None
    assert os.path.exists(res.locked_receipt_path)

    # Immutability verification: locked to 0400
    mode = os.stat(res.locked_receipt_path).st_mode & 0o777
    assert mode == 0o400


# 9. Evidence Admission Through Frozen Science Verifier
def test_adv_09_evidence_admission_through_frozen_science_verifier(precommit_env):
    """
    Test 9: Verifies that final candidate admission is governed exclusively by the frozen
    Section 5.4 verifier (PopulationRankingVerifier) and that the verifier hash is preserved.
    """
    env = precommit_env
    td = env["dir"]
    auth_pub_hex = env["auth_pub_hex"]
    client = env["client"]
    worker_priv = env["worker_priv"]
    worker_pub_hex = env["worker_pub_hex"]

    run_id = "run_gate3_frozen_eval"
    grid = [
        {"candidate_id": f"c_{i:02d}", "configuration_sha256": hashlib.sha256(f"cfg_{i}".encode()).hexdigest()}
        for i in range(32)
    ]
    contract = client.seal_run_contract({
        "run_id": run_id,
        "dataset_id": "synth_study_pilot",
        "group_id": "grp_stage1_pilot",
        "learner_id": "RidgeClassifier",
        "preprocessing_recipe_id": "recipe_standard_scaler",
        "metric_name": "accuracy",
        "metric_direction": "MAXIMIZE",
        "candidate_grid": grid,
        "trusted_worker_pubkeys": [worker_pub_hex]
    })

    # Build 32 candidates: 30 successes + 2 failures
    candidates = []
    for i in range(30):
        c = make_signed_candidate(
            worker_priv=worker_priv,
            candidate_id=grid[i]["candidate_id"],
            run_id=run_id,
            metric_val=round(0.95 - (i * 0.01), 4),
            cfg_hash=grid[i]["configuration_sha256"],
            dataset_id="synth_study_pilot",
            group_id="grp_stage1_pilot",
            learner_id="RidgeClassifier",
            recipe_id="recipe_standard_scaler",
            metric_name="accuracy",
            status="SUCCESS"
        )
        candidates.append(c)
    for i in range(30, 32):
        c = make_signed_candidate(
            worker_priv=worker_priv,
            candidate_id=grid[i]["candidate_id"],
            run_id=run_id,
            metric_val=None,
            cfg_hash=grid[i]["configuration_sha256"],
            dataset_id="synth_study_pilot",
            group_id="grp_stage1_pilot",
            learner_id="RidgeClassifier",
            recipe_id="recipe_standard_scaler",
            metric_name="accuracy",
            status="FAILED"
        )
        candidates.append(c)

    # Set up host trust anchor for frozen verifier consultation
    HostTrustAnchor.unlock_verification()
    HostTrustAnchor.reset_default()
    host_state = HostStateStore(trusted_authority_pubkeys={auth_pub_hex}, privileged=True)
    host_state.register_authority(auth_pub_hex)
    host_state.seal_run_contract(run_id, contract)

    verifier = PopulationRankingVerifier()
    ranked = verifier.canonicalize_and_rank_population(
        candidates=candidates,
        run_contract=contract,
        host_state=host_state,
        trusted_authority_pubkeys={auth_pub_hex}
    )
    assert len(ranked) == 32

    # Top 16 upper-half admitted
    admitted = verifier.admit_training_target(
        ranked[0],
        ranked,
        run_contract=contract,
        host_state=host_state,
        trusted_authority_pubkeys={auth_pub_hex}
    )
    assert admitted is True

    # Lower-half rejected
    with pytest.raises(PopulationRankingError) as exc_low:
        verifier.admit_training_target(
            ranked[16],
            ranked,
            run_contract=contract,
            host_state=host_state,
            trusted_authority_pubkeys={auth_pub_hex}
        )
    assert exc_low.value.code == "RANK_BELOW_MEDIAN_VIOLATION"

    # Failures rejected
    with pytest.raises(PopulationRankingError) as exc_fail:
        verifier.admit_training_target(
            ranked[30],
            ranked,
            run_contract=contract,
            host_state=host_state,
            trusted_authority_pubkeys={auth_pub_hex}
        )
    assert exc_fail.value.code == "NON_SUCCESS_ADMISSION_REJECTED"

    # Verify frozen Section 5.4 verifier code hash untouched
    test_src = os.path.join(os.getcwd(), "tests/v6/test_prospective_protocol_synthetic.py")
    with open(test_src, "r", encoding="utf-8") as f:
        content = f.read()
    code_start_marker = "import hashlib\nimport io\nimport json\nimport re\nimport rfc8785\nfrom cryptography.hazmat.primitives.asymmetric import ed25519"
    code_end_marker = '    return {\n        "RESERVATION_INVENTORY_CUSTODY": custody_result["RESERVATION_INVENTORY_CUSTODY"],\n        "RESERVED_SPLIT_NON_OVERLAP": non_overlap_result["RESERVED_SPLIT_NON_OVERLAP"],\n        "PROSPECTIVE_DATASET_ADMISSION": non_overlap_result["PROSPECTIVE_DATASET_ADMISSION"],\n        "gate_status": "GATE_PASSED" if non_overlap_result["RESERVED_SPLIT_NON_OVERLAP"] == "VERIFIED" else "GATE_BLOCKED"\n    }\n'
    p1 = content.find(code_start_marker)
    p2 = content.find(code_end_marker) + len(code_end_marker)
    code = content[p1:p2]
    h = hashlib.sha256(code.encode("utf-8")).hexdigest()
    assert h == "37b859a63f7c85c6d112d5ec3825377ed202688cebbe644731bbcb57074058df"


# 10. Runtime Host Daemon Termination Blocks Evidence Custody
def test_adv_10_runtime_commitment_revocation_blocks_evidence_custody(precommit_env):
    """
    Test 10: Contract is initially bound with valid precommitment, but before artifact
    admission the daemon connection is terminated. Re-checking host commitment at evidence
    admission fails closed, downgrading to WORKER_SIGNATURE_VALID_SYNTHETIC.
    """
    env = precommit_env
    td = env["dir"]
    auth_pub_hex = env["auth_pub_hex"]
    client = env["client"]
    daemon = env["daemon"]
    worker_priv = env["worker_priv"]
    worker_pub_hex = env["worker_pub_hex"]

    grid = [{"candidate_id": "c_00", "configuration_sha256": "0" * 64}] + [
        {"candidate_id": f"c_{i:02d}", "configuration_sha256": f"{i:02d}" + "0"*62} for i in range(1, 32)
    ]
    contract = client.seal_run_contract({
        "run_id": "run_runtime_term",
        "dataset_id": "synth_study_pilot",
        "group_id": "grp_stage1_pilot",
        "learner_id": "RidgeClassifier",
        "preprocessing_recipe_id": "recipe_standard_scaler",
        "metric_name": "accuracy",
        "metric_direction": "MAXIMIZE",
        "candidate_grid": grid,
        "trusted_worker_pubkeys": [worker_pub_hex]
    })

    sup = VixanaSandboxSupervisor(
        base_runtime_dir=os.path.join(td, "sub_10"),
        network_isolated=True,
        pinned_authority_pubkey_hex=auth_pub_hex
    )
    sup.bind_authoritative_run_contract(contract, host_client=client)

    # Stop daemon before worker execution finishes / artifact admission
    daemon.stop()

    script = create_simple_worker(td, worker_priv, "w_10.py")
    res = sup.execute_worker("c_00", script, run_id="run_runtime_term")

    # Prove SCIENCE_AUTHENTICATED was prevented by admission-time re-check
    assert res.process_success is True
    assert res.status == "SUCCESS"
    assert res.evidence_status == "WORKER_SIGNATURE_VALID_SYNTHETIC"
    assert res.evidence_status != "SCIENCE_AUTHENTICATED"
    assert res.is_evidence_authenticated is False



# 11. Subclass with Overridden IPC Methods and Orphaned Unix Socket
def test_adv_11_subclassed_host_client_with_orphaned_unix_socket_fails_closed(precommit_env):
    """
    Test 11: Reproduces the exact independent qualification counterexample:
    A subclass of VixanaHostClient overriding health_ping(), get_run_commitment(),
    and get_active_snapshot(), whose socket_path points to an existing but unserved
    orphaned Unix socket (or valid signed dictionaries returned from memory without daemon communication),
    MUST fail closed.
    Proves:
    1. Subclass with overridden IPC methods is rejected with SUBSTITUTED_HOST_CLIENT_REJECTED.
    2. Duck-typed fake client is rejected with SUBSTITUTED_HOST_CLIENT_REJECTED.
    3. Exact instance with monkey-patched overridden methods is rejected with SUBSTITUTED_HOST_CLIENT_REJECTED.
    4. _durable_precommitment_verified remains strictly False.
    5. SCIENCE_AUTHENTICATED is impossible.
    """
    env = precommit_env
    td = env["dir"]
    auth_priv = env["auth_priv"]
    auth_pub_hex = env["auth_pub_hex"]
    client = env["client"]
    worker_priv = env["worker_priv"]
    worker_pub_hex = env["worker_pub_hex"]

    grid = [{"candidate_id": f"c_{i:02d}", "configuration_sha256": f"{i:02d}" + "0"*62} for i in range(32)]
    contract = client.seal_run_contract({
        "run_id": "run_adv_fake_client",
        "dataset_id": "synth_study_pilot",
        "group_id": "grp_stage1_pilot",
        "learner_id": "RidgeClassifier",
        "preprocessing_recipe_id": "recipe_standard_scaler",
        "metric_name": "accuracy",
        "metric_direction": "MAXIMIZE",
        "candidate_grid": grid,
        "trusted_worker_pubkeys": [worker_pub_hex]
    })

    # Prepare a valid signed snapshot
    snap_body = {
        "version": "vixana-host-snapshot/v1",
        "epoch": 1,
        "authority_pubkey_hex": auth_pub_hex,
        "sealed_run_ids": [contract["run_id"]],
        "ledger_head_sha256": {}
    }
    valid_signed_snapshot = {
        "body": snap_body,
        "signature_hex": auth_priv.sign(rfc8785.dumps(snap_body)).hex()
    }

    # 1. Create an existing but unserved (orphaned) Unix domain socket
    orphaned_sock = os.path.join(td, "orphaned_unserved.sock")
    s_orph = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s_orph.bind(orphaned_sock)
    s_orph.close()
    assert os.path.exists(orphaned_sock) and stat.S_ISSOCK(os.stat(orphaned_sock).st_mode)

    # Subclass with overridden IPC methods pointing to unserved socket
    class SubclassOverriddenOrphanedSocket(VixanaHostClient):
        def health_ping(self):
            return {"authority_pubkey_hex": auth_pub_hex}

        def get_run_commitment(self, run_id):
            return contract

        def get_active_snapshot(self):
            return valid_signed_snapshot

    sub_client = SubclassOverriddenOrphanedSocket(
        socket_path=orphaned_sock,
        pinned_authority_pubkey_hex=auth_pub_hex
    )

    sup = VixanaSandboxSupervisor(
        base_runtime_dir=os.path.join(td, "sub_11"),
        network_isolated=True,
        pinned_authority_pubkey_hex=auth_pub_hex
    )

    # Subclass MUST be rejected fail-closed
    with pytest.raises(SandboxError) as exc_sub:
        sup.bind_authoritative_run_contract(contract, host_client=sub_client)
    assert exc_sub.value.code == "SUBSTITUTED_HOST_CLIENT_REJECTED"
    assert sup._durable_precommitment_verified is False

    # 2. Duck-typed fake client MUST also be rejected fail-closed
    class DuckTypedFakeClient:
        def __init__(self):
            self.socket_path = orphaned_sock
            self.pinned_pubkey = auth_pub_hex

        def health_ping(self):
            return {"authority_pubkey_hex": auth_pub_hex}

        def get_run_commitment(self, run_id):
            return contract

        def get_active_snapshot(self):
            return valid_signed_snapshot

    with pytest.raises(SandboxError) as exc_duck:
        sup.bind_authoritative_run_contract(contract, host_client=DuckTypedFakeClient())
    assert exc_duck.value.code == "SUBSTITUTED_HOST_CLIENT_REJECTED"

    # 3. Exact VixanaHostClient with monkey-patched method overrides MUST be rejected
    patched_client = VixanaHostClient(
        socket_path=orphaned_sock,
        pinned_authority_pubkey_hex=auth_pub_hex
    )
    patched_client.health_ping = lambda: {"authority_pubkey_hex": auth_pub_hex}
    with pytest.raises(SandboxError) as exc_patched:
        sup.bind_authoritative_run_contract(contract, host_client=patched_client)
    assert exc_patched.value.code == "SUBSTITUTED_HOST_CLIENT_REJECTED"

    # 4. Evidential worker execution on supervisor with unverified precommitment MUST fail closed
    script = create_simple_worker(td, worker_priv, "w_11.py")
    with pytest.raises(SandboxError) as exc_custody:
        sup.execute_worker("c_00", script, run_id="run_adv_fake_client", require_science_custody=True)
    assert exc_custody.value.code == "MISSING_DURABLE_HOST_PRECOMMITMENT"


# 12. Dead Daemon Whose Socket Pathname Still Exists
def test_adv_12_dead_daemon_with_existing_socket_fails_closed(precommit_env):
    """
    Test 12: Proves rejection when an exact VixanaHostClient (not a subclass, no method overrides)
    points to a dead daemon whose socket pathname still exists on disk (an orphaned Unix socket inode).
    Supervisor-owned IPC connects over the socket -> connection refused -> fails closed with HOST_DAEMON_UNAVAILABLE.
    """
    env = precommit_env
    td = env["dir"]
    auth_pub_hex = env["auth_pub_hex"]
    client = env["client"]
    worker_priv = env["worker_priv"]
    worker_pub_hex = env["worker_pub_hex"]

    grid = [{"candidate_id": f"c_{i:02d}", "configuration_sha256": f"{i:02d}" + "0"*62} for i in range(32)]
    contract = client.seal_run_contract({
        "run_id": "run_dead_daemon",
        "dataset_id": "synth_study_pilot",
        "group_id": "grp_stage1_pilot",
        "learner_id": "RidgeClassifier",
        "preprocessing_recipe_id": "recipe_standard_scaler",
        "metric_name": "accuracy",
        "metric_direction": "MAXIMIZE",
        "candidate_grid": grid,
        "trusted_worker_pubkeys": [worker_pub_hex]
    })

    dead_sock = os.path.join(td, "dead_daemon_existing.sock")
    s_dead = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s_dead.bind(dead_sock)
    s_dead.close()
    assert os.path.exists(dead_sock) and stat.S_ISSOCK(os.stat(dead_sock).st_mode)

    # Exact VixanaHostClient instance pointing to dead socket
    dead_client = VixanaHostClient(
        socket_path=dead_sock,
        pinned_authority_pubkey_hex=auth_pub_hex
    )

    sup = VixanaSandboxSupervisor(
        base_runtime_dir=os.path.join(td, "sub_12_dead"),
        network_isolated=True,
        pinned_authority_pubkey_hex=auth_pub_hex
    )

    with pytest.raises(SandboxError) as exc_dead:
        sup.bind_authoritative_run_contract(contract, host_client=dead_client)
    assert exc_dead.value.code == "HOST_DAEMON_UNAVAILABLE"
    assert sup._durable_precommitment_verified is False

    script = create_simple_worker(td, worker_priv, "w_12_dead.py")
    with pytest.raises(SandboxError) as exc_custody:
        sup.execute_worker("c_00", script, run_id="run_dead_daemon", require_science_custody=True)
    assert exc_custody.value.code == "MISSING_DURABLE_HOST_PRECOMMITMENT"


# 13. Attacker-Controlled Replacement Socket
def test_adv_13_attacker_controlled_replacement_socket_fails_closed(precommit_env):
    """
    Test 13: Proves rejection of an attacker-controlled replacement socket:
    1. Attacker daemon running on replacement socket with attacker authority key -> AUTHORITY_PINNING_MISMATCH.
    2. Replacement of socket at admission time -> fails closed, downgrades custody to synthetic.
    """
    env = precommit_env
    td = env["dir"]
    auth_pub_hex = env["auth_pub_hex"]
    client = env["client"]
    worker_priv = env["worker_priv"]
    worker_pub_hex = env["worker_pub_hex"]

    grid = [{"candidate_id": f"c_{i:02d}", "configuration_sha256": f"{i:02d}" + "0"*62} for i in range(32)]
    contract = client.seal_run_contract({
        "run_id": "run_atk_socket",
        "dataset_id": "synth_study_pilot",
        "group_id": "grp_stage1_pilot",
        "learner_id": "RidgeClassifier",
        "preprocessing_recipe_id": "recipe_standard_scaler",
        "metric_name": "accuracy",
        "metric_direction": "MAXIMIZE",
        "candidate_grid": grid,
        "trusted_worker_pubkeys": [worker_pub_hex]
    })

    # Sub-case A: Replacement socket running attacker daemon
    attacker_priv = ed25519.Ed25519PrivateKey.generate()
    attacker_daemon = VixanaHostDaemon(
        runtime_dir=os.path.join(td, "attacker_daemon_runtime"),
        private_key=attacker_priv
    )
    attacker_daemon.start()
    try:
        attacker_client = VixanaHostClient(
            socket_path=attacker_daemon.socket_path,
            pinned_authority_pubkey_hex=auth_pub_hex
        )
        sup = VixanaSandboxSupervisor(
            base_runtime_dir=os.path.join(td, "sub_13_atk"),
            network_isolated=True,
            pinned_authority_pubkey_hex=auth_pub_hex
        )
        with pytest.raises(SandboxError) as exc_atk:
            sup.bind_authoritative_run_contract(contract, host_client=attacker_client)
        assert exc_atk.value.code == "AUTHORITY_PINNING_MISMATCH"
    finally:
        attacker_daemon.stop()

    # Sub-case B: Socket terminated / replaced before admission time
    sup_adm = VixanaSandboxSupervisor(
        base_runtime_dir=os.path.join(td, "sub_13_adm"),
        network_isolated=True,
        pinned_authority_pubkey_hex=auth_pub_hex
    )
    sup_adm.bind_authoritative_run_contract(contract, host_client=client)
    assert sup_adm._durable_precommitment_verified is True

    # Intentionally corrupt or redirect host_socket_path to a dead socket at admission time
    dead_adm_sock = os.path.join(td, "dead_admission.sock")
    s_d = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s_d.bind(dead_adm_sock)
    s_d.close()
    sup_adm._host_socket_path = dead_adm_sock

    script = create_simple_worker(td, worker_priv, "w_13_adm.py")
    res = sup_adm.execute_worker("c_00", script, run_id="run_atk_socket")
    assert res.process_success is True
    assert res.status == "SUCCESS"
    # Because admission-time IPC to replacement dead socket failed, evidence custody downgraded to synthetic
    assert res.evidence_status == "WORKER_SIGNATURE_VALID_SYNTHETIC"
    assert res.is_evidence_authenticated is False
    assert res.evidence_status != "SCIENCE_AUTHENTICATED"


# 14. Mocked Client Available Exclusively for Non-Evidential Synthetic Testing
def test_adv_14_mock_client_available_only_for_non_evidential_synthetic_testing(precommit_env):
    """
    Test 14: Verifies that mock host clients can be used for synthetic diagnostic testing
    only when explicitly declared (allow_synthetic_mock=True), but can NEVER establish
    _durable_precommitment_verified=True or receive SCIENCE_AUTHENTICATED evidence custody.
    """
    env = precommit_env
    td = env["dir"]
    auth_pub_hex = env["auth_pub_hex"]
    client = env["client"]
    worker_priv = env["worker_priv"]
    worker_pub_hex = env["worker_pub_hex"]

    grid = [{"candidate_id": f"c_{i:02d}", "configuration_sha256": f"{i:02d}" + "0"*62} for i in range(32)]
    contract = client.seal_run_contract({
        "run_id": "run_adv_mock_synthetic",
        "dataset_id": "synth_study_pilot",
        "group_id": "grp_stage1_pilot",
        "learner_id": "RidgeClassifier",
        "preprocessing_recipe_id": "recipe_standard_scaler",
        "metric_name": "accuracy",
        "metric_direction": "MAXIMIZE",
        "candidate_grid": grid,
        "trusted_worker_pubkeys": [worker_pub_hex]
    })

    class SyntheticDiagnosticMockClient:
        pinned_pubkey = auth_pub_hex

        def health_ping(self):
            return {"authority_pubkey_hex": auth_pub_hex}

        def get_run_commitment(self, run_id):
            return contract

        def get_active_snapshot(self):
            return {"body": {"epoch": 1, "sealed_run_ids": [contract["run_id"]]}}

    mock_client = SyntheticDiagnosticMockClient()

    sup = VixanaSandboxSupervisor(
        base_runtime_dir=os.path.join(td, "sub_14"),
        network_isolated=True,
        pinned_authority_pubkey_hex=auth_pub_hex,
        allow_synthetic_mock=True
    )

    # Binding with allow_synthetic_mock=True succeeds for synthetic testing
    sup.bind_authoritative_run_contract(contract, host_client=mock_client, allow_synthetic_mock=True)

    # BUT precommitment is explicitly unverified (cannot be True for mock)
    assert sup._durable_precommitment_verified is False

    script = create_simple_worker(td, worker_priv, "w_14.py")

    # Evidential execution fails closed
    with pytest.raises(SandboxError) as exc_ev:
        sup.execute_worker("c_00", script, run_id="run_adv_mock_synthetic", require_science_custody=True)
    assert exc_ev.value.code == "MISSING_DURABLE_HOST_PRECOMMITMENT"

    # Non-evidential synthetic execution runs safely
    res = sup.execute_worker("c_00", script, run_id="run_adv_mock_synthetic", require_science_custody=False)
    assert res.process_success is True
    assert res.status == "SUCCESS"
    assert res.evidence_status == "WORKER_SIGNATURE_VALID_SYNTHETIC"
    assert res.evidence_status != "SCIENCE_AUTHENTICATED"
    assert res.is_evidence_authenticated is False


