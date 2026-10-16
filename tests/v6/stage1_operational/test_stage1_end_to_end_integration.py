"""
Vixana V6 — Stage 1 Cross-Process End-to-End Integration Demonstration
STEP_ID: VIXANA_V6_DESIGN2_GATE4_STAGE1_OPERATIONAL_TRUST_AND_CUSTODY_REMEDIATION1

Demonstrates complete, authenticated cross-process lifecycle:
1. Host authority daemon (vixana-hostd) seals run contract over Unix socket IPC.
2. 32 sandboxed workers evaluated under cgroups v2 and network namespaces.
3. Quorum >= 16 verified (30 successes, 2 authenticated failures).
4. Unauthenticated fabricated receipts ("00"*64) are proven rejected by verifier.
5. Authoritative deterministic ranking & upper-half admission via frozen Gate 3 PopulationRankingVerifier.
6. Ledger head committed into durable WAL.
7. Host daemon restart recovery from active.wal verified with pinned authority key.
8. Machine-readable audit report emitted.
"""

import os
import sys
import time
import uuid
import json
import shutil
import hashlib
import tempfile
import pytest
from cryptography.hazmat.primitives.asymmetric import ed25519

from backend.automl.v6.stage1_operational.hostd import (
    VixanaHostDaemon,
    VixanaHostClient,
    canonical_json_bytes,
)
from backend.automl.v6.stage1_operational.sandbox import VixanaSandboxSupervisor
from scripts.verify_pilot_candidate_manifest import generate_32_candidate_manifest
from tests.v6.test_prospective_protocol_synthetic import (
    PopulationRankingVerifier,
    PopulationRankingError,
    HostStateStore,
    HostTrustAnchor,
    canonical_json
)


@pytest.fixture(autouse=True)
def reset_host_trust():
    HostTrustAnchor.unlock_verification()
    HostTrustAnchor.reset_default()
    yield
    HostTrustAnchor.unlock_verification()
    HostTrustAnchor.reset_default()


@pytest.fixture
def e2e_env():
    td = tempfile.mkdtemp(prefix="vixana_e2e_stage1_")
    token = "science_token_" + uuid.uuid4().hex
    
    daemon = VixanaHostDaemon(runtime_dir=td, science_capability_token=token)
    daemon.start()

    client = VixanaHostClient(
        socket_path=daemon.socket_path,
        science_capability_token=token,
        pinned_authority_pubkey_hex=daemon.public_key_hex
    )

    supervisor = VixanaSandboxSupervisor(
        base_runtime_dir=os.path.join(td, "sandboxes"),
        memory_max_mb=64,
        tasks_max=16,
        default_timeout_seconds=4.0
    )

    yield {
        "dir": td,
        "token": token,
        "daemon": daemon,
        "client": client,
        "supervisor": supervisor,
        "pubkey": daemon.public_key_hex
    }

    daemon.stop()
    shutil.rmtree(td, ignore_errors=True)


def test_stage1_full_cross_process_e2e_demonstration(e2e_env):
    td = e2e_env["dir"]
    token = e2e_env["token"]
    daemon = e2e_env["daemon"]
    client = e2e_env["client"]
    sup = e2e_env["supervisor"]
    authority_pub_hex = e2e_env["pubkey"]

    # 1. Science supervisor constructs 32-candidate grid with verified canonical digests
    manifest = generate_32_candidate_manifest()
    grid = [
        {
            "candidate_id": c["candidate_id"],
            "configuration_sha256": c["configuration_sha256"]
        }
        for c in manifest
    ]
    assert len(grid) == 32
    assert grid[0]["candidate_id"] == "c_00"
    assert grid[0]["configuration_sha256"] == "0507d9e2e1cae0a1097fa228485354404994ebf4805c271c6d4ca0c10e4cd489"

    # Generate dedicated Ed25519 worker keypair
    worker_priv = ed25519.Ed25519PrivateKey.generate()
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()
    sup.register_trusted_worker_keys({worker_pub_hex})

    run_id = "run_stage1_e2e_01"
    contract_args = {
        "run_id": run_id,
        "dataset_id": "synth_study_pilot",
        "group_id": "grp_stage1_pilot",
        "learner_id": "RidgeClassifier",
        "preprocessing_recipe_id": "recipe_standard_scaler",
        "metric_name": "accuracy",
        "metric_direction": "MAXIMIZE",
        "candidate_grid": grid,
        "trusted_worker_pubkeys": [worker_pub_hex]
    }

    # 2. Host daemon seals the contract over Unix socket IPC into durable WAL
    sealed_contract = client.seal_run_contract(contract_args)
    assert sealed_contract["run_id"] == run_id
    assert sealed_contract["authority_pubkey_hex"] == authority_pub_hex
    assert "signature_hex" in sealed_contract
    print("\n[E2E] Run contract authenticated and sealed by host daemon.")

    # Bind authoritative host-sealed contract into supervisor
    sup.bind_authoritative_run_contract(sealed_contract, authority_pub_hex, host_client=client)

    # Register in in-memory host trust anchor for frozen verifier consultation
    host_state = HostStateStore(trusted_authority_pubkeys={authority_pub_hex}, privileged=True)
    host_state.register_authority(authority_pub_hex)
    host_state.seal_run_contract(run_id, sealed_contract)

    # 3. Create synthetic worker script
    worker_script_path = os.path.join(td, "e2e_worker.py")
    worker_code = f"""
import os, sys, json, hashlib, time
import rfc8785
from cryptography.hazmat.primitives.asymmetric import ed25519

cid = os.environ["VIXANA_CANDIDATE_ID"]
scratch = os.environ["VIXANA_SCRATCH_DIR"]
receipt_path = os.environ["VIXANA_OUTPUT_RECEIPT"]
model_path = os.environ["VIXANA_OUTPUT_MODEL"]

# Worker key hex
priv_bytes = bytes.fromhex("{worker_priv.private_bytes_raw().hex()}")
worker_priv = ed25519.Ed25519PrivateKey.from_private_bytes(priv_bytes)

# Read mode from command line
mode = sys.argv[1] if len(sys.argv) > 1 else "SUCCESS"
score = float(sys.argv[2]) if len(sys.argv) > 2 else 0.5
cfg_hash = sys.argv[3] if len(sys.argv) > 3 else "0"*64

if mode == "SUCCESS":
    model_data = {{
        "schema_version": "vixana.v6.linear-model-artifact/1.0",
        "model_family": "RidgeClassifier",
        "candidate_id": cid,
        "feature_count": 4,
        "feature_names": ["f0", "f1", "f2", "f3"],
        "preprocessing": {{
            "recipe_id": "recipe_standard_scaler",
            "mean": [0.0, 0.0, 0.0, 0.0],
            "scale": [1.0, 1.0, 1.0, 1.0]
        }},
        "coefficients": [0.1, 0.2, 0.3, 0.4],
        "intercept": 0.05,
        "classes": [0, 1]
    }}
    with open(model_path, "w") as f:
        json.dump(model_data, f)

    receipt_body = {{
        "version": "vixana-worker-receipt/v2",
        "run_id": "{run_id}",
        "candidate_id": cid,
        "configuration_sha256": cfg_hash,
        "dataset_id": "synth_study_pilot",
        "group_id": "grp_stage1_pilot",
        "learner_id": "RidgeClassifier",
        "preprocessing_recipe_id": "recipe_standard_scaler",
        "status": "SUCCESS",
        "metric_name": "accuracy",
        "metric_value": score
    }}
else:
    # Authenticated failure: status is TIMEOUT or FAILED, metric_value is None
    receipt_body = {{
        "version": "vixana-worker-receipt/v2",
        "run_id": "{run_id}",
        "candidate_id": cid,
        "configuration_sha256": cfg_hash,
        "dataset_id": "synth_study_pilot",
        "group_id": "grp_stage1_pilot",
        "learner_id": "RidgeClassifier",
        "preprocessing_recipe_id": "recipe_standard_scaler",
        "status": mode,
        "metric_name": "accuracy",
        "metric_value": None
    }}

sig_bytes = worker_priv.sign(rfc8785.dumps(receipt_body))
receipt = dict(receipt_body)
receipt["worker_pubkey_hex"] = "{worker_pub_hex}"
receipt["worker_signature_hex"] = sig_bytes.hex()

with open(receipt_path, "w") as f:
    json.dump(receipt, f)
"""
    with open(worker_script_path, "w", encoding="utf-8") as f:
        f.write(worker_code)

    # 4. Dispatch 32 sandboxed worker tasks
    # 30 SUCCESS, 1 TIMEOUT, 1 FAILED -> exactly 30 successes + 2 authenticated failures
    results = []
    collected_receipts = []
    for i, c in enumerate(manifest):
        cid = c["candidate_id"]
        cfg_hash = c["configuration_sha256"]
        
        if i == 30:
            mode = "TIMEOUT"
            score = 0.0
        elif i == 31:
            mode = "FAILED"
            score = 0.0
        else:
            mode = "SUCCESS"
            # Deterministic spread of accuracy scores (0.95 down to 0.66)
            score = round(0.95 - (i * 0.01), 4)

        res = sup.execute_worker(
            candidate_id=cid,
            worker_script_path=worker_script_path,
            worker_args=[mode, str(score), cfg_hash],
            timeout_seconds=4.0,
            run_id=run_id
        )
        results.append(res)
        assert res.receipt is not None, f"Candidate {cid} produced no receipt"
        if mode == "SUCCESS":
            assert res.evidence_status == "SCIENCE_AUTHENTICATED"
            assert res.is_evidence_authenticated is True
            assert res.is_worker_signature_valid is True
        else:
            assert res.evidence_status == "AUTHENTICATED_FAILURE"
            assert res.is_worker_signature_valid is True
        collected_receipts.append(res.receipt)

    assert len(collected_receipts) == 32
    successes = [c for c in collected_receipts if c["status"] == "SUCCESS"]
    failures = [c for c in collected_receipts if c["status"] != "SUCCESS"]
    assert len(successes) == 30, f"Expected 30 successes, got {len(successes)}"
    assert len(failures) == 2, f"Expected 2 failures, got {len(failures)}"
    assert len(successes) >= 16, f"Quorum failed: {len(successes)} < 16"
    print(f"[E2E] Sandboxes completed: 30 successes + 2 failures (Quorum >= 16 PASS).")

    # 5. Adversarial Probe: Verify that manufactured unauthenticated failures fail closed
    manufactured_pop = list(collected_receipts)
    bad_receipt = dict(manufactured_pop[31])
    bad_receipt["worker_signature_hex"] = "00" * 64
    manufactured_pop[31] = bad_receipt

    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.canonicalize_and_rank_population(
            candidates=manufactured_pop,
            run_contract=sealed_contract,
            host_state=host_state
        )
    assert exc_info.value.code == "UNAUTHENTICATED_CANDIDATE_REJECTED"
    print("[E2E] Adversarial probe verified: Manufactured '00'*64 signature rejected by frozen verifier.")

    # 6. Authoritative Population Ranking via Frozen Science Verifier
    authoritative_ranked = PopulationRankingVerifier.canonicalize_and_rank_population(
        candidates=collected_receipts,
        run_contract=sealed_contract,
        host_state=host_state
    )
    assert len(authoritative_ranked) == 32

    # Verify deterministic ranking order
    auth_ids = [c["candidate_id"] for c in authoritative_ranked]
    assert auth_ids[0] == "c_00"  # Highest score 0.95
    assert auth_ids[29] == "c_29" # Lowest success score 0.66
    assert auth_ids[30] in ("c_30", "c_31") # Failures ranked after successes

    # Authoritative Admission of Upper Half (Top 16) via frozen verifier
    admitted = authoritative_ranked[:16]
    rejected = authoritative_ranked[16:]
    assert len(admitted) == 16
    assert len(rejected) == 16

    for rank_idx in range(16):
        target = authoritative_ranked[rank_idx]
        assert PopulationRankingVerifier.admit_training_target(
            target_receipt=target,
            population=collected_receipts,
            run_contract=sealed_contract,
            host_state=host_state
        ) is True

    # Ranks 17..30 lower-half successes rejected
    for rank_idx in range(16, 30):
        target = authoritative_ranked[rank_idx]
        with pytest.raises(PopulationRankingError) as exc_info:
            PopulationRankingVerifier.admit_training_target(
                target_receipt=target,
                population=collected_receipts,
                run_contract=sealed_contract,
                host_state=host_state
            )
        assert exc_info.value.code == "RANK_BELOW_MEDIAN_VIOLATION"

    # Ranks 31..32 failures rejected
    for rank_idx in range(30, 32):
        target = authoritative_ranked[rank_idx]
        with pytest.raises(PopulationRankingError) as exc_info:
            PopulationRankingVerifier.admit_training_target(
                target_receipt=target,
                population=collected_receipts,
                run_contract=sealed_contract,
                host_state=host_state
            )
        assert exc_info.value.code == "NON_SUCCESS_ADMISSION_REJECTED"

    print(f"[E2E] Frozen Science verifier admission complete. 16 eligible candidates admitted, 16 rejected.")

    # 7. Commit ledger head anchor
    head_sha256 = hashlib.sha256(canonical_json_bytes([c["configuration_sha256"] for c in authoritative_ranked])).hexdigest()
    client.record_ledger_head(run_id, head_sha256, sequence=1)
    
    head_info = client.get_ledger_head(run_id)
    assert head_info["head_sha256"] == head_sha256
    assert head_info["sequence"] == 1
    print("[E2E] Ledger head committed and verified.")

    # 8. Restart daemon and verify persistence from durable WAL
    daemon_priv = daemon._private_key
    daemon.stop()
    daemon2 = VixanaHostDaemon(runtime_dir=td, science_capability_token=token, private_key=daemon_priv)
    daemon2.start()
    try:
        client2 = VixanaHostClient(
            socket_path=daemon2.socket_path,
            pinned_authority_pubkey_hex=authority_pub_hex,
            science_capability_token=token
        )
        head_after = client2.get_ledger_head(run_id)
        assert head_after["head_sha256"] == head_sha256
        assert head_after["sequence"] == 1
        
        contract_after = client2.get_run_commitment(run_id)
        assert contract_after["signature_hex"] == sealed_contract["signature_hex"]
        print("[E2E] State survived daemon restart and verified from durable WAL.")
    finally:
        daemon2.stop()

    # 9. Produce machine-readable audit report JSON
    audit_report = {
        "step_id": "VIXANA_V6_DESIGN2_GATE4_STAGE1_OPERATIONAL_TRUST_AND_CUSTODY_REMEDIATION1",
        "run_id": run_id,
        "dataset_id": contract_args["dataset_id"],
        "learner_id": contract_args["learner_id"],
        "population_size": 32,
        "successful_count": len(successes),
        "failed_count": len(failures),
        "quorum_threshold": 16,
        "quorum_passed": True,
        "head_sha256": head_sha256,
        "top_admitted_candidate_id": admitted[0]["candidate_id"],
        "top_score": admitted[0]["metric_value"],
        "admitted_candidate_ids": [c["candidate_id"] for c in admitted],
        "rejected_candidate_ids": [c["candidate_id"] for c in rejected],
        "audit_timestamp": int(time.time()),
        "status": "PASS"
    }
    report_path = os.path.join(td, "stage1_e2e_audit_report.json")
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(audit_report, f, indent=2)
    print(f"[E2E] Machine-readable audit report emitted: {report_path}")
