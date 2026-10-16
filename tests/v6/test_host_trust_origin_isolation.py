#!/usr/bin/env python3
"""
Vixana V6 — Host Trust Origin Isolation & Adversarial Regressions
STEP_ID: VIXANA_V6_DESIGN2_GATE3_MANDATORY_AUTHORITATIVE_COMMITMENT_CLOSURE1

Adversarial regressions qualifying host-trust origin isolation, WORM contract sealing,
monotonic sequence protection, and tamper-evident host attestations against caller substitution.

Companion regression suite to the 94-case qualification specification.
"""

import hashlib
import json
import os
import sys
import pytest
from cryptography.hazmat.primitives.asymmetric import ed25519

# Dynamic module binding ensuring identical module instance under pytest
_base_mod = sys.modules.get("v6.test_prospective_protocol_synthetic") or sys.modules.get("tests.v6.test_prospective_protocol_synthetic") or sys.modules.get("test_prospective_protocol_synthetic")
if _base_mod is None:
    for _k, _m in list(sys.modules.items()):
        if _m and "test_prospective_protocol_synthetic" in _k:
            _base_mod = _m
            break
if _base_mod is None:
    try:
        from v6 import test_prospective_protocol_synthetic as _base_mod
    except ImportError:
        try:
            from tests.v6 import test_prospective_protocol_synthetic as _base_mod
        except ImportError:
            import test_prospective_protocol_synthetic as _base_mod

HostTrustAnchor = _base_mod.HostTrustAnchor
HostStateStore = _base_mod.HostStateStore
AuthenticatedHostTrustSnapshot = _base_mod.AuthenticatedHostTrustSnapshot
ReadOnlyHostTrust = _base_mod.ReadOnlyHostTrust
CommittedRunContract = _base_mod.CommittedRunContract
PopulationRankingVerifier = _base_mod.PopulationRankingVerifier
CryptographicLedgerVerifier = _base_mod.CryptographicLedgerVerifier
PopulationRankingError = _base_mod.PopulationRankingError
CryptographicLedgerError = _base_mod.CryptographicLedgerError
make_committed_run_contract = _base_mod.make_committed_run_contract
make_signed_candidate = _base_mod.make_signed_candidate
assert_exact_error_code = _base_mod.assert_exact_error_code
canonical_json = _base_mod.canonical_json
is_valid_sha256_hex = _base_mod.is_valid_sha256_hex
resolve_host_trust = _base_mod.resolve_host_trust


@pytest.fixture(autouse=True)
def _reset_host_trust_isolation_fixture():
    HostTrustAnchor.unlock_verification()
    HostTrustAnchor.reset_default()
    yield
    HostTrustAnchor.unlock_verification()
    HostTrustAnchor.reset_default()


def test_regression_1_attacker_substituted_host_state_store_admission_rejected():
    """Test R.1: Attacker-Substituted HostStateStore Admission Attempt -> UNTRUSTED_HOST_TRUST_ORIGIN."""
    owner_ca_priv = ed25519.Ed25519PrivateKey.generate()
    owner_ca_pub_hex = owner_ca_priv.public_key().public_bytes_raw().hex()
    legit_host_state = HostStateStore(trusted_authority_pubkeys={owner_ca_pub_hex}, privileged=True)

    worker_priv = ed25519.Ed25519PrivateKey.generate()
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()
    trusted_workers = {worker_pub_hex}
    active_run = "run_iso_001"

    grid = [{"candidate_id": f"c_{i:02d}", "configuration_sha256": hashlib.sha256(f"cfg_{i}".encode()).hexdigest()} for i in range(32)]
    
    # 1. Seal legitimate MAXIMIZE contract
    legit_contract = make_committed_run_contract(
        active_run, grid, trusted_workers, metric_direction="MAXIMIZE",
        authority_priv=owner_ca_priv, register_in_host=True, host_state=legit_host_state
    )

    # 2. 32 signed worker receipts
    population = [
        make_signed_candidate(worker_priv, f"c_{i:02d}", active_run, metric_val=float(32 - i), cfg_hash=grid[i]["configuration_sha256"])
        for i in range(32)
    ]
    # Candidate ranked 32/32 (last place under MAXIMIZE)
    c32 = population[31]
    with pytest.raises(PopulationRankingError) as exc_legit:
        PopulationRankingVerifier.admit_training_target(
            c32, population=population, run_contract=legit_contract, host_state=legit_host_state
        )
    assert_exact_error_code(exc_legit, "RANK_BELOW_MEDIAN_VIOLATION")

    # 3. Attacker constructs separate HostStateStore(privileged=True) with attacker-generated authority B
    attacker_ca_priv = ed25519.Ed25519PrivateKey.generate()
    attacker_ca_pub_hex = attacker_ca_priv.public_key().public_bytes_raw().hex()
    attacker_store = HostStateStore(trusted_authority_pubkeys={attacker_ca_pub_hex}, privileged=True)

    # 4. Attacker signs and seals a MINIMIZE contract
    attacker_contract = make_committed_run_contract(
        active_run, grid, trusted_workers, metric_direction="MINIMIZE",
        authority_priv=attacker_ca_priv, register_in_host=True, host_state=attacker_store
    )

    # 5. Attacker passes substituted privileged host store to admit_training_target: must fail closed
    with pytest.raises(PopulationRankingError) as exc_untrusted_host:
        PopulationRankingVerifier.admit_training_target(
            c32, population=population, run_contract=attacker_contract, host_state=attacker_store
        )
    assert_exact_error_code(exc_untrusted_host, "UNTRUSTED_HOST_TRUST_ORIGIN")

    # 6. Attacker passes unprivileged host store: also fails closed
    unpriv_store = HostStateStore(trusted_authority_pubkeys={attacker_ca_pub_hex}, privileged=False)
    with pytest.raises(PopulationRankingError) as exc_unpriv_host:
        PopulationRankingVerifier.admit_training_target(
            c32, population=population, run_contract=attacker_contract, host_state=unpriv_store
        )
    assert_exact_error_code(exc_unpriv_host, "UNTRUSTED_HOST_TRUST_ORIGIN")

    # 7. Positive control: genuinely provisioned upper-half candidate on Host A succeeds
    assert PopulationRankingVerifier.admit_training_target(
        population[0], population=population, run_contract=legit_contract, host_state=legit_host_state
    )


def test_regression_2_attacker_substituted_read_only_host_trust_admission_rejected():
    """Test R.2: Attacker-Substituted ReadOnlyHostTrust / Alien Snapshot -> UNTRUSTED_HOST_TRUST_ORIGIN."""
    attacker_ca_priv = ed25519.Ed25519PrivateKey.generate()
    attacker_ca_pub_hex = attacker_ca_priv.public_key().public_bytes_raw().hex()
    alien_root_priv = ed25519.Ed25519PrivateKey.generate()
    
    attacker_store = HostStateStore(
        trusted_authority_pubkeys={attacker_ca_pub_hex}, privileged=False, alien_root_priv=alien_root_priv
    )
    # 1. Attacker attempt to create alien snapshot fails closed
    with pytest.raises(PopulationRankingError) as exc_alien_snap:
        attacker_store.as_read_only()
    assert_exact_error_code(exc_alien_snap, "UNTRUSTED_HOST_TRUST_ORIGIN")

    # 2. Attacker crafts custom alien ReadOnlyHostTrust object and passes to verifier
    class AlienReadOnlyTrust:
        def __init__(self, pubkeys, commitments):
            self.trusted_authority_pubkeys = frozenset(pubkeys)
            self._sealed = commitments
        def has_sealed_commitment(self, run_id): return run_id in self._sealed
        def get_sealed_commitment(self, run_id): return self._sealed.get(run_id)

    worker_priv = ed25519.Ed25519PrivateKey.generate()
    trusted_workers = {worker_priv.public_key().public_bytes_raw().hex()}
    active_run = "run_iso_002"
    grid = [{"candidate_id": f"c_{i:02d}", "configuration_sha256": hashlib.sha256(f"cfg_{i}".encode()).hexdigest()} for i in range(32)]
    
    attacker_contract = make_committed_run_contract(
        active_run, grid, trusted_workers, metric_direction="MAXIMIZE",
        authority_priv=attacker_ca_priv, register_in_host=False
    )
    alien_trust_obj = AlienReadOnlyTrust([attacker_ca_pub_hex], {active_run: "fake_digest"})
    population = [
        make_signed_candidate(worker_priv, f"c_{i:02d}", active_run, metric_val=float(32 - i), cfg_hash=grid[i]["configuration_sha256"])
        for i in range(32)
    ]

    with pytest.raises(PopulationRankingError) as exc_alien_obj:
        PopulationRankingVerifier.admit_training_target(
            population[0], population=population, run_contract=attacker_contract, host_state=alien_trust_obj
        )
    assert_exact_error_code(exc_alien_obj, "UNTRUSTED_HOST_TRUST_ORIGIN")


def test_regression_3_mutated_internal_state_of_read_only_trust_snapshot_fails_closed():
    """Test R.3: In-Memory Mutation of Read-Only Trust Snapshot -> TAMPERED_HOST_TRUST_SNAPSHOT."""
    owner_ca_priv = ed25519.Ed25519PrivateKey.generate()
    owner_ca_pub_hex = owner_ca_priv.public_key().public_bytes_raw().hex()
    legit_host_state = HostStateStore(trusted_authority_pubkeys={owner_ca_pub_hex}, privileged=True)

    worker_priv = ed25519.Ed25519PrivateKey.generate()
    trusted_workers = {worker_priv.public_key().public_bytes_raw().hex()}
    active_run = "run_iso_003"
    grid = [{"candidate_id": f"c_{i:02d}", "configuration_sha256": hashlib.sha256(f"cfg_{i}".encode()).hexdigest()} for i in range(32)]

    legit_contract = make_committed_run_contract(
        active_run, grid, trusted_workers, metric_direction="MAXIMIZE",
        authority_priv=owner_ca_priv, register_in_host=True, host_state=legit_host_state
    )
    population = [
        make_signed_candidate(worker_priv, f"c_{i:02d}", active_run, metric_val=float(32 - i), cfg_hash=grid[i]["configuration_sha256"])
        for i in range(32)
    ]

    # Obtain legitimate snapshot
    legit_snap = legit_host_state.as_read_only()

    # Attacker performs in-memory modification of internal state
    alien_auth = ed25519.Ed25519PrivateKey.generate().public_key().public_bytes_raw().hex()
    legit_snap._trusted_authority_pubkeys = frozenset({alien_auth})

    with pytest.raises(PopulationRankingError) as exc_tampered:
        PopulationRankingVerifier.admit_training_target(
            population[0], population=population, run_contract=legit_contract, host_state=legit_snap
        )
    assert_exact_error_code(exc_tampered, "TAMPERED_HOST_TRUST_SNAPSHOT")


def test_regression_4_resealing_minimize_contract_after_maximize_sealed_fails_closed():
    """Test R.4: Resealing MINIMIZE Contract After MAXIMIZE Sealed -> SEALED_CONTRACT_ALREADY_COMMITTED."""
    owner_ca_priv = ed25519.Ed25519PrivateKey.generate()
    owner_ca_pub_hex = owner_ca_priv.public_key().public_bytes_raw().hex()
    legit_host_state = HostStateStore(trusted_authority_pubkeys={owner_ca_pub_hex}, privileged=True)

    worker_priv = ed25519.Ed25519PrivateKey.generate()
    trusted_workers = {worker_priv.public_key().public_bytes_raw().hex()}
    active_run = "run_iso_004"
    grid = [{"candidate_id": f"c_{i:02d}", "configuration_sha256": hashlib.sha256(f"cfg_{i}".encode()).hexdigest()} for i in range(32)]

    # 1. Seal legitimate MAXIMIZE contract
    make_committed_run_contract(
        active_run, grid, trusted_workers, metric_direction="MAXIMIZE",
        authority_priv=owner_ca_priv, register_in_host=True, host_state=legit_host_state
    )

    # 2. Attempt to reseal with MINIMIZE contract
    with pytest.raises(PopulationRankingError) as exc_reseal:
        make_committed_run_contract(
            active_run, grid, trusted_workers, metric_direction="MINIMIZE",
            authority_priv=owner_ca_priv, register_in_host=True, host_state=legit_host_state
        )
    assert_exact_error_code(exc_reseal, "SEALED_CONTRACT_ALREADY_COMMITTED")


def test_regression_5_re_registering_authority_through_verification_code_rejected():
    """Test R.5: Re-Registering Authority Through Verification-Reachable Code -> UNAUTHORIZED_HOST_PROVISIONING."""
    owner_ca_priv = ed25519.Ed25519PrivateKey.generate()
    owner_ca_pub_hex = owner_ca_priv.public_key().public_bytes_raw().hex()
    legit_host_state = HostStateStore(trusted_authority_pubkeys={owner_ca_pub_hex}, privileged=True)
    snap = legit_host_state.as_read_only()

    alien_auth = ed25519.Ed25519PrivateKey.generate().public_key().public_bytes_raw().hex()
    with pytest.raises(PopulationRankingError) as exc_unauth_reg:
        snap.register_authority(alien_auth)
    assert_exact_error_code(exc_unauth_reg, "UNAUTHORIZED_HOST_PROVISIONING")


def test_regression_6_replacing_sealed_digest_for_existing_run_rejected():
    """Test R.6: Replacing Sealed Digest for Existing Run -> SEALED_CONTRACT_ALREADY_COMMITTED."""
    legit_host_state = HostStateStore(trusted_authority_pubkeys=set(), privileged=True)
    legit_host_state.seal_run_contract("run_iso_006", "digest_alpha_11111111111111111111111111111111")
    
    with pytest.raises(PopulationRankingError) as exc_replace:
        legit_host_state.seal_run_contract("run_iso_006", "digest_beta_22222222222222222222222222222222")
    assert_exact_error_code(exc_replace, "SEALED_CONTRACT_ALREADY_COMMITTED")


def test_regression_7_stale_ledger_head_substitution_via_attacker_host_store_rejected():
    """Test R.7: Ledger Freshness Stale Head Substitution via Attacker Store -> UNTRUSTED_HOST_TRUST_ORIGIN."""
    owner_ca_priv = ed25519.Ed25519PrivateKey.generate()
    owner_ca_pub_hex = owner_ca_priv.public_key().public_bytes_raw().hex()
    legit_host_state = HostStateStore(trusted_authority_pubkeys={owner_ca_pub_hex}, privileged=True)
    active_run = "run_iso_007"

    # Legitimate host state at sequence 7 with root B
    legit_host_state.record_ledger_sequence(active_run, 7)
    legit_host_state.record_committed_head(active_run, "root_B_7777777777777777777777777777777777777777777777777777777777777777")

    # Attacker generates older ledger head at sequence 1 with root A signed by unauthorized authority
    attacker_ca = ed25519.Ed25519PrivateKey.generate()
    attacker_ca_pub_hex = attacker_ca.public_key().public_bytes_raw().hex()
    root_A = "root_A_1111111111111111111111111111111111111111111111111111111111111111"
    old_body = {"merkle_root_sha256": root_A, "run_id": active_run, "sequence_number": 1}
    old_sig = attacker_ca.sign(canonical_json(old_body)).hex()
    old_envelope = {
        "merkle_root_sha256": root_A,
        "run_id": active_run,
        "sequence_number": 1,
        "authority_pubkey_hex": attacker_ca_pub_hex,
        "signature_hex": old_sig
    }

    # Attacker constructs replacement HostStateStore (even with privileged=True)
    attacker_store = HostStateStore(trusted_authority_pubkeys={attacker_ca_pub_hex}, privileged=True)
    attacker_store.record_ledger_sequence(active_run, 1)
    attacker_store.record_committed_head(active_run, root_A)

    with pytest.raises(CryptographicLedgerError) as exc_custody_origin:
        CryptographicLedgerVerifier.verify_merkle_root_custody(
            signed_head_envelope=old_envelope,
            expected_head_root=root_A,
            active_run_id=active_run,
            host_state=attacker_store
        )
    assert_exact_error_code(exc_custody_origin, "UNTRUSTED_HOST_TRUST_ORIGIN")


def test_regression_8_resetting_or_replacing_host_registry_during_verification_rejected():
    """Test R.8: Resetting or Replacing Host Trust Registry During Verification -> UNAUTHORIZED_HOST_PROVISIONING."""
    HostTrustAnchor.lock_for_verification()
    try:
        with pytest.raises(PopulationRankingError) as exc_lock_reset:
            HostTrustAnchor.reset_default()
        assert_exact_error_code(exc_lock_reset, "UNAUTHORIZED_HOST_PROVISIONING")
    finally:
        HostTrustAnchor.unlock_verification()


def test_regression_9_missing_or_invalid_host_context_attestation_fails_closed():
    """Test R.9: Missing or Invalid Host-Context Attestation -> MISSING_AUTHENTICATED_HOST_TRUST / INVALID_HOST_TRUST_ATTESTATION / TAMPERED_HOST_TRUST_SNAPSHOT."""
    # 1. Missing active host trust when None passed and none provisioned
    orig_active = HostTrustAnchor.get_active_host_snapshot()
    HostTrustAnchor.set_active_host_snapshot(None)
    try:
        with pytest.raises(PopulationRankingError) as exc_missing:
            resolve_host_trust(None)
        assert_exact_error_code(exc_missing, "MISSING_AUTHENTICATED_HOST_TRUST")
    finally:
        HostTrustAnchor.set_active_host_snapshot(orig_active)

    # 2a. Missing required attestation fields
    incomplete_envelope = {
        "host_trust_version": "vixana-host-trust/v1",
        "host_root_pubkey_hex": HostTrustAnchor.get_pinned_root_pubkey(),
        "payload_digest_sha256": "fake_digest",
        "signature_hex": None,
        "payload": {}
    }
    with pytest.raises(PopulationRankingError) as exc_missing_fld:
        AuthenticatedHostTrustSnapshot(incomplete_envelope)
    assert_exact_error_code(exc_missing_fld, "INVALID_HOST_TRUST_ATTESTATION")

    # 2b. Cryptographically invalid signature over valid digest
    dummy_payload = {
        "trusted_authority_pubkeys": [],
        "sealed_run_commitments": {},
        "run_sequence_numbers": {},
        "committed_ledger_heads": {}
    }
    dummy_digest = hashlib.sha256(canonical_json(dummy_payload)).hexdigest()
    bad_sig_envelope = {
        "host_trust_version": "vixana-host-trust/v1",
        "host_root_pubkey_hex": HostTrustAnchor.get_pinned_root_pubkey(),
        "payload_digest_sha256": dummy_digest,
        "signature_hex": "00" * 64,
        "payload": dummy_payload
    }
    with pytest.raises(PopulationRankingError) as exc_bad_sig:
        AuthenticatedHostTrustSnapshot(bad_sig_envelope)
    assert_exact_error_code(exc_bad_sig, "INVALID_HOST_TRUST_ATTESTATION")

    # 2c. Tampered digest
    tampered_digest_envelope = {
        "host_trust_version": "vixana-host-trust/v1",
        "host_root_pubkey_hex": HostTrustAnchor.get_pinned_root_pubkey(),
        "payload_digest_sha256": "wrong_digest_value",
        "signature_hex": "00" * 64,
        "payload": dummy_payload
    }
    with pytest.raises(PopulationRankingError) as exc_tampered_dig:
        AuthenticatedHostTrustSnapshot(tampered_digest_envelope)
    assert_exact_error_code(exc_tampered_dig, "TAMPERED_HOST_TRUST_SNAPSHOT")


def test_regression_10_tampered_candidate_signed_group_id_rejected():
    """Test R.10: Tampered Signed Candidate Group Identity -> UNAUTHENTICATED_CANDIDATE_REJECTED / CONTRACT_GROUP_MISMATCH."""
    owner_ca_priv = ed25519.Ed25519PrivateKey.generate()
    owner_ca_pub_hex = owner_ca_priv.public_key().public_bytes_raw().hex()
    host_state = HostStateStore(trusted_authority_pubkeys={owner_ca_pub_hex}, privileged=True)

    worker_priv = ed25519.Ed25519PrivateKey.generate()
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()
    trusted_workers = {worker_pub_hex}
    active_run = "run_r10_group"

    grid = [{"candidate_id": f"c_{i:02d}", "configuration_sha256": hashlib.sha256(f"cfg_{i}".encode()).hexdigest()} for i in range(32)]
    contract = make_committed_run_contract(
        active_run, grid, trusted_workers, metric_direction="MAXIMIZE", group_id="GROUP_GOOD",
        authority_priv=owner_ca_priv, register_in_host=True, host_state=host_state
    )

    # 1. Sign complete population with group_id = GROUP_BAD
    bad_group_pop = [
        make_signed_candidate(
            worker_priv, f"c_{i:02d}", active_run, metric_val=float(32 - i),
            cfg_hash=grid[i]["configuration_sha256"], group_id="GROUP_BAD"
        )
        for i in range(32)
    ]

    # 2. Alter only group_id field to GROUP_GOOD without updating worker signature
    tampered_pop = [dict(c) for c in bad_group_pop]
    for c in tampered_pop:
        c["group_id"] = "GROUP_GOOD"

    # 3. Attempt admission with tampered group_id: fails closed with signature invalidation
    with pytest.raises(PopulationRankingError) as exc_tampered:
        PopulationRankingVerifier.admit_training_target(
            tampered_pop[0], population=tampered_pop, run_contract=contract, host_state=host_state
        )
    assert_exact_error_code(exc_tampered, "UNAUTHENTICATED_CANDIDATE_REJECTED")

    # 4. Attempt admission with unmodified bad_group_pop: fails closed with CONTRACT_GROUP_MISMATCH
    with pytest.raises(PopulationRankingError) as exc_mismatch:
        PopulationRankingVerifier.admit_training_target(
            bad_group_pop[0], population=bad_group_pop, run_contract=contract, host_state=host_state
        )
    assert_exact_error_code(exc_mismatch, "CONTRACT_GROUP_MISMATCH")


def test_regression_11_stale_host_state_snapshot_replay_rejected():
    """Test R.11: Stale Host-State Snapshot Replay -> STALE_HOST_TRUST_SNAPSHOT / SEQUENCE_ROLLBACK_BLOCKED (Counterexample 2)."""
    owner_ca_priv = ed25519.Ed25519PrivateKey.generate()
    owner_ca_pub_hex = owner_ca_priv.public_key().public_bytes_raw().hex()
    legit_host_state = HostStateStore(trusted_authority_pubkeys={owner_ca_pub_hex}, privileged=True)
    active_run = "run_freshness_011"

    # 1. Host establishes state at sequence 0 with root 0
    leaf_0 = hashlib.sha256(b"receipt_seq0").hexdigest()
    root_0 = CryptographicLedgerVerifier.compute_merkle_root([leaf_0], enforce_rfc6962=True)
    legit_host_state.record_ledger_sequence(active_run, 0)
    legit_host_state.record_committed_head(active_run, root_0)

    # 2. Host signs snapshot at sequence 0
    old_snapshot = legit_host_state.create_authenticated_snapshot()

    # 3. Authentic old head signed for sequence 0
    old_head_body = {"merkle_root_sha256": root_0, "run_id": active_run, "sequence_number": 0}
    old_head_sig = owner_ca_priv.sign(canonical_json(old_head_body)).hex()
    old_signed_head = {
        "merkle_root_sha256": root_0,
        "run_id": active_run,
        "sequence_number": 0,
        "authority_pubkey_hex": owner_ca_pub_hex,
        "signature_hex": old_head_sig
    }

    # 4. Host advances authoritative sequence to 5 with root 5 and publishes new active state
    leaf_5 = hashlib.sha256(b"receipt_seq5").hexdigest()
    root_5 = CryptographicLedgerVerifier.compute_merkle_root([leaf_5], enforce_rfc6962=True)
    legit_host_state.record_ledger_sequence(active_run, 5)
    legit_host_state.record_committed_head(active_run, root_5)
    active_snapshot = legit_host_state.publish_active_snapshot()

    # 5. Caller submits old sequence-0 snapshot with authentic old signed head: must fail closed with STALE_HOST_TRUST_SNAPSHOT
    with pytest.raises(CryptographicLedgerError) as exc_stale:
        CryptographicLedgerVerifier.verify_merkle_root_custody(
            signed_head_envelope=old_signed_head,
            expected_head_root=root_0,
            active_run_id=active_run,
            host_state=old_snapshot
        )
    assert_exact_error_code(exc_stale, "STALE_HOST_TRUST_SNAPSHOT")

    # 6a. Caller submits old sequence-0 signed head against active host state (root mismatch): fails closed with COMMITTED_HEAD_MISMATCH
    with pytest.raises(CryptographicLedgerError) as exc_head_mismatch:
        CryptographicLedgerVerifier.verify_merkle_root_custody(
            signed_head_envelope=old_signed_head,
            expected_head_root=root_0,
            active_run_id=active_run,
            host_state=legit_host_state
        )
    assert_exact_error_code(exc_head_mismatch, "COMMITTED_HEAD_MISMATCH")

    # 6b. Caller submits head matching current root but rolled-back sequence (seq 0 < 5): fails closed with SEQUENCE_ROLLBACK_BLOCKED
    rollback_body = {"merkle_root_sha256": root_5, "run_id": active_run, "sequence_number": 0}
    rollback_sig = owner_ca_priv.sign(canonical_json(rollback_body)).hex()
    rollback_head = {
        "merkle_root_sha256": root_5,
        "run_id": active_run,
        "sequence_number": 0,
        "authority_pubkey_hex": owner_ca_pub_hex,
        "signature_hex": rollback_sig
    }
    with pytest.raises(CryptographicLedgerError) as exc_rollback:
        CryptographicLedgerVerifier.verify_merkle_root_custody(
            signed_head_envelope=rollback_head,
            expected_head_root=root_5,
            active_run_id=active_run,
            host_state=legit_host_state
        )
    assert_exact_error_code(exc_rollback, "SEQUENCE_ROLLBACK_BLOCKED")

    # 7. Positive control: current authenticated state and signed sequence-5 head succeeds
    new_head_body = {"merkle_root_sha256": root_5, "run_id": active_run, "sequence_number": 5}
    new_head_sig = owner_ca_priv.sign(canonical_json(new_head_body)).hex()
    new_signed_head = {
        "merkle_root_sha256": root_5,
        "run_id": active_run,
        "sequence_number": 5,
        "authority_pubkey_hex": owner_ca_pub_hex,
        "signature_hex": new_head_sig
    }
    assert CryptographicLedgerVerifier.verify_merkle_root_custody(
        signed_head_envelope=new_signed_head,
        expected_head_root=root_5,
        active_run_id=active_run,
        min_sequence_number=5,
        expected_sequence_number=5,
        committed_head_root=root_5,
        host_state=legit_host_state
    )
    assert CryptographicLedgerVerifier.verify_merkle_root_custody(
        signed_head_envelope=new_signed_head,
        expected_head_root=root_5,
        active_run_id=active_run,
        min_sequence_number=5,
        expected_sequence_number=5,
        committed_head_root=root_5,
        host_state=active_snapshot
    )


def test_regression_12_same_authority_host_state_store_substitution_rejected():
    """Test R.12: Same-Authority HostStateStore Substitution Attempt -> UNTRUSTED_HOST_TRUST_ORIGIN.
    
    Adversarial counterexample qualifying Finding 1:
    Host A establishes an authoritative MAXIMIZE run. Candidate c_31 is ranked 32/32 (lower half)
    and must be rejected. An attacker creates a substitute HostStateStore using the SAME already-trusted
    authority key A, seals a conflicting MINIMIZE contract for the run, and submits that store to
    the admission verifier to force admission of candidate c_31.
    The verifier must reject the candidate fail-closed with UNTRUSTED_HOST_TRUST_ORIGIN.
    """
    owner_ca_priv = ed25519.Ed25519PrivateKey.generate()
    owner_ca_pub_hex = owner_ca_priv.public_key().public_bytes_raw().hex()
    legit_host_state = HostStateStore(trusted_authority_pubkeys={owner_ca_pub_hex}, privileged=True)

    worker_priv = ed25519.Ed25519PrivateKey.generate()
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()
    trusted_workers = {worker_pub_hex}
    active_run = "run_same_auth_iso_001"

    grid = [{"candidate_id": f"c_{i:02d}", "configuration_sha256": hashlib.sha256(f"cfg_{i}".encode()).hexdigest()} for i in range(32)]

    # 1. Authoritative Host A seals genuine MAXIMIZE run contract
    legit_contract = make_committed_run_contract(
        active_run, grid, trusted_workers, metric_direction="MAXIMIZE",
        authority_priv=owner_ca_priv, register_in_host=True, host_state=legit_host_state
    )

    # 2. 32 signed worker receipts (scores 32.0 down to 1.0)
    population = [
        make_signed_candidate(worker_priv, f"c_{i:02d}", active_run, metric_val=float(32 - i), cfg_hash=grid[i]["configuration_sha256"])
        for i in range(32)
    ]
    c31 = population[31]  # Score 1.0, last place (rank 32) under MAXIMIZE

    # 3. Candidate c_31 is legitimately rejected under MAXIMIZE
    with pytest.raises(PopulationRankingError) as exc_legit:
        PopulationRankingVerifier.admit_training_target(
            c31, population=population, run_contract=legit_contract, host_state=legit_host_state
        )
    assert_exact_error_code(exc_legit, "RANK_BELOW_MEDIAN_VIOLATION")

    # 4. Attacker constructs a separate caller-controlled HostStateStore using the SAME trusted key A
    attacker_store = HostStateStore(trusted_authority_pubkeys={owner_ca_pub_hex}, privileged=True)

    # 5. Attacker signs and seals a conflicting MINIMIZE contract for the same run in the substitute store
    attacker_contract = make_committed_run_contract(
        active_run, grid, trusted_workers, metric_direction="MINIMIZE",
        authority_priv=owner_ca_priv, register_in_host=True, host_state=attacker_store
    )

    # 6. Attacker passes substitute store + MINIMIZE contract to admit c_31 -> Must fail closed
    with pytest.raises(PopulationRankingError) as exc_sub:
        PopulationRankingVerifier.admit_training_target(
            c31, population=population, run_contract=attacker_contract, host_state=attacker_store
        )
    assert_exact_error_code(exc_sub, "UNTRUSTED_HOST_TRUST_ORIGIN")

    # 7. Attacker attempts admission with MINIMIZE contract under default trust (host_state=None) -> Fails closed
    with pytest.raises(PopulationRankingError) as exc_default:
        PopulationRankingVerifier.admit_training_target(
            c31, population=population, run_contract=attacker_contract, host_state=None
        )
    assert_exact_error_code(exc_default, "CONTRACT_IDENTITY_MISMATCH")

    # 8. Genuine Host A positive control admits upper half (16 candidates)
    for c in population[:16]:
        assert PopulationRankingVerifier.admit_training_target(
            c, population=population, run_contract=legit_contract, host_state=legit_host_state
        )


def test_regression_13_unpublish_advanced_authoritative_state_stale_resolution_rejected():
    """Test R.13: Authoritative State Advance Without Published Snapshot Rejection -> STALE_HOST_TRUST_SNAPSHOT.
    
    Adversarial counterexample qualifying Finding 2:
    When the authoritative host state advances to a newer epoch, the default resolve_host_trust(None)
    path must enforce the same freshness verification as explicit snapshot resolution.
    If an older snapshot is active or presented after state advance, both default and explicit
    trust resolution must fail closed with STALE_HOST_TRUST_SNAPSHOT until the host explicitly
    publishes an updated snapshot.
    """
    owner_ca_priv = ed25519.Ed25519PrivateKey.generate()
    owner_ca_pub_hex = owner_ca_priv.public_key().public_bytes_raw().hex()
    legit_host_state = HostStateStore(trusted_authority_pubkeys={owner_ca_pub_hex}, privileged=True)
    active_run = "run_freshness_check_001"

    # Capture initial active snapshot
    initial_snapshot = HostTrustAnchor.get_active_host_snapshot()
    assert initial_snapshot is not None
    initial_epoch = initial_snapshot.epoch

    # Authoritative store advances sequence multiple times without publishing an updated snapshot
    legit_host_state.record_ledger_sequence(active_run, 1)
    legit_host_state.record_ledger_sequence(active_run, 2)
    legit_host_state.record_ledger_sequence(active_run, 5)

    assert legit_host_state.epoch > initial_epoch
    assert HostTrustAnchor.get_active_epoch() > initial_snapshot.epoch

    # 1. Default resolution resolve_host_trust(None) must detect stale active snapshot and fail closed
    with pytest.raises(PopulationRankingError) as exc_default_stale:
        resolve_host_trust(None)
    assert_exact_error_code(exc_default_stale, "STALE_HOST_TRUST_SNAPSHOT")

    # 2. Explicit resolution with older snapshot must also fail closed
    with pytest.raises(PopulationRankingError) as exc_explicit_stale:
        resolve_host_trust(initial_snapshot)
    assert_exact_error_code(exc_explicit_stale, "STALE_HOST_TRUST_SNAPSHOT")

    # 3. Positive control: Host publishes active snapshot
    published_snapshot = legit_host_state.publish_active_snapshot()
    assert published_snapshot.epoch == legit_host_state.epoch

    # Both pathways now succeed cleanly
    resolved_default = resolve_host_trust(None)
    assert resolved_default.epoch == published_snapshot.epoch

    resolved_explicit = resolve_host_trust(published_snapshot)
    assert resolved_explicit.epoch == published_snapshot.epoch


def test_regression_14_uncommitted_run_substitute_store_and_snapshot_admission_rejected():
    """Test R.14: Uncommitted-Run Substitute Store and Snapshot Admission Rejection -> MISSING_SEALED_RUN_COMMITMENT.

    Adversarial counterexample qualifying Finding A:
    Authoritative Host A has authority key A, but has never sealed run X ('run_uncommitted_admission_x').
    An attacker creates a caller-controlled HostStateStore with the SAME trusted authority key A,
    and seals run X under MINIMIZE. The attacker submits candidate c_31 (score 1.0, rank 32
    under legitimate MAXIMIZE, rank 1 under attacker MINIMIZE) for admission.

    The verifier must reject candidate admission fail-closed across all resolution pathways:
    1. host_state=attacker_store -> MISSING_SEALED_RUN_COMMITMENT
    2. host_state=attacker_snapshot -> MISSING_SEALED_RUN_COMMITMENT
    3. host_state=None (default trust) -> MISSING_SEALED_RUN_COMMITMENT

    Positive control: Genuine Host A seals a legitimate MAXIMIZE run; the genuine 32-candidate
    population admits the upper 16 candidates.
    """
    owner_ca_priv = ed25519.Ed25519PrivateKey.generate()
    owner_ca_pub_hex = owner_ca_priv.public_key().public_bytes_raw().hex()
    legit_host_state = HostStateStore(trusted_authority_pubkeys={owner_ca_pub_hex}, privileged=True)

    worker_priv = ed25519.Ed25519PrivateKey.generate()
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()
    trusted_workers = {worker_pub_hex}
    uncommitted_run = "run_uncommitted_admission_x"

    grid = [{"candidate_id": f"c_{i:02d}", "configuration_sha256": hashlib.sha256(f"cfg_{i}".encode()).hexdigest()} for i in range(32)]

    # 1. Attacker constructs a caller-controlled store with the same trusted authority key
    attacker_store = HostStateStore(trusted_authority_pubkeys={owner_ca_pub_hex}, privileged=True)

    # 2. Attacker seals run X under MINIMIZE in attacker_store (Host A has never sealed run X)
    attacker_contract = make_committed_run_contract(
        uncommitted_run, grid, trusted_workers, metric_direction="MINIMIZE",
        authority_priv=owner_ca_priv, register_in_host=True, host_state=attacker_store
    )

    # 3. 32-candidate population where c_31 has lowest score (1.0)
    population = [
        make_signed_candidate(worker_priv, f"c_{i:02d}", uncommitted_run, metric_val=float(32 - i), cfg_hash=grid[i]["configuration_sha256"])
        for i in range(32)
    ]
    c31 = population[31]

    # Attacker root-signed snapshot
    attacker_snapshot = attacker_store.create_authenticated_snapshot()

    # 4. Pathway 1: caller passes host_state=attacker_store -> must fail closed
    with pytest.raises(PopulationRankingError) as exc_store:
        PopulationRankingVerifier.admit_training_target(
            c31, population=population, run_contract=attacker_contract, host_state=attacker_store
        )
    assert_exact_error_code(exc_store, "MISSING_SEALED_RUN_COMMITMENT")

    # 5. Pathway 2: caller passes host_state=attacker_snapshot -> must fail closed
    with pytest.raises(PopulationRankingError) as exc_snapshot:
        PopulationRankingVerifier.admit_training_target(
            c31, population=population, run_contract=attacker_contract, host_state=attacker_snapshot
        )
    assert_exact_error_code(exc_snapshot, "MISSING_SEALED_RUN_COMMITMENT")

    # 6. Pathway 3: caller passes host_state=None -> must fail closed
    with pytest.raises(PopulationRankingError) as exc_default:
        PopulationRankingVerifier.admit_training_target(
            c31, population=population, run_contract=attacker_contract, host_state=None
        )
    assert_exact_error_code(exc_default, "MISSING_SEALED_RUN_COMMITMENT")

    # 7. Positive control: Authoritative Host A pre-commits legitimate run
    legit_run = "run_legit_ctrl_r14"
    legit_contract = make_committed_run_contract(
        legit_run, grid, trusted_workers, metric_direction="MAXIMIZE",
        authority_priv=owner_ca_priv, register_in_host=True, host_state=legit_host_state
    )
    legit_population = [
        make_signed_candidate(worker_priv, f"c_{i:02d}", legit_run, metric_val=float(32 - i), cfg_hash=grid[i]["configuration_sha256"])
        for i in range(32)
    ]
    for c in legit_population[:16]:
        assert PopulationRankingVerifier.admit_training_target(
            c, population=legit_population, run_contract=legit_contract, host_state=legit_host_state
        )


def test_regression_15_uncommitted_run_substitute_store_and_snapshot_ledger_rejected():
    """Test R.15: Uncommitted-Run Substitute Store and Snapshot Ledger Custody Rejection -> MISSING_COMMITTED_HEAD_ANCHOR.

    Adversarial counterexample qualifying Finding B:
    Authoritative Host A has no sequence or committed head for run X ('run_uncommitted_ledger_x').
    A caller constructs a substitute HostStateStore (or snapshot) with authority key A and records
    sequence 0 and root_x for run X. The caller presents a signed head envelope for run X.

    The verifier must reject ledger head custody across all resolution pathways:
    1. host_state=sub_store -> MISSING_COMMITTED_HEAD_ANCHOR
    2. host_state=sub_snapshot -> MISSING_COMMITTED_HEAD_ANCHOR
    3. host_state=None (default trust) -> MISSING_COMMITTED_HEAD_ANCHOR

    Positive control: Authoritative Host A records sequence 3 and committed head for a valid run;
    ledger head custody verification succeeds.
    """
    owner_ca_priv = ed25519.Ed25519PrivateKey.generate()
    owner_ca_pub_hex = owner_ca_priv.public_key().public_bytes_raw().hex()
    legit_host_state = HostStateStore(trusted_authority_pubkeys={owner_ca_pub_hex}, privileged=True)

    uncommitted_run = "run_uncommitted_ledger_x"
    leaf_x = hashlib.sha256(b"receipt_uncommitted_x").hexdigest()
    root_x = CryptographicLedgerVerifier.compute_merkle_root([leaf_x], enforce_rfc6962=True)

    # 1. Substitute store records sequence 0 and root_x for uncommitted_run
    sub_store = HostStateStore(trusted_authority_pubkeys={owner_ca_pub_hex}, privileged=True)
    sub_store.record_ledger_sequence(uncommitted_run, 0)
    sub_store.record_committed_head(uncommitted_run, root_x)
    sub_snapshot = sub_store.create_authenticated_snapshot()

    # 2. Signed head envelope for uncommitted_run
    head_body = {"merkle_root_sha256": root_x, "run_id": uncommitted_run, "sequence_number": 0}
    head_sig = owner_ca_priv.sign(canonical_json(head_body)).hex()
    signed_head = {
        "merkle_root_sha256": root_x,
        "run_id": uncommitted_run,
        "sequence_number": 0,
        "authority_pubkey_hex": owner_ca_pub_hex,
        "signature_hex": head_sig
    }

    # 3. Pathway 1: caller passes host_state=sub_store -> fails closed
    with pytest.raises(CryptographicLedgerError) as exc_store:
        CryptographicLedgerVerifier.verify_merkle_root_custody(
            signed_head_envelope=signed_head,
            expected_head_root=root_x,
            active_run_id=uncommitted_run,
            host_state=sub_store
        )
    assert_exact_error_code(exc_store, "MISSING_COMMITTED_HEAD_ANCHOR")

    # 4. Pathway 2: caller passes host_state=sub_snapshot -> fails closed
    with pytest.raises(CryptographicLedgerError) as exc_snapshot:
        CryptographicLedgerVerifier.verify_merkle_root_custody(
            signed_head_envelope=signed_head,
            expected_head_root=root_x,
            active_run_id=uncommitted_run,
            host_state=sub_snapshot
        )
    assert_exact_error_code(exc_snapshot, "MISSING_COMMITTED_HEAD_ANCHOR")

    # 5. Pathway 3: caller passes host_state=None -> fails closed
    with pytest.raises(CryptographicLedgerError) as exc_default:
        CryptographicLedgerVerifier.verify_merkle_root_custody(
            signed_head_envelope=signed_head,
            expected_head_root=root_x,
            active_run_id=uncommitted_run,
            host_state=None
        )
    assert_exact_error_code(exc_default, "MISSING_COMMITTED_HEAD_ANCHOR")

    # 6. Positive control: Authoritative Host A records sequence 3 and committed head for legit run
    legit_run = "run_legit_ctrl_r15"
    leaf_ctrl = hashlib.sha256(b"receipt_ctrl_15").hexdigest()
    root_ctrl = CryptographicLedgerVerifier.compute_merkle_root([leaf_ctrl], enforce_rfc6962=True)
    legit_host_state.record_ledger_sequence(legit_run, 3)
    legit_host_state.record_committed_head(legit_run, root_ctrl)
    legit_host_state.publish_active_snapshot()

    ctrl_head_body = {"merkle_root_sha256": root_ctrl, "run_id": legit_run, "sequence_number": 3}
    ctrl_head_sig = owner_ca_priv.sign(canonical_json(ctrl_head_body)).hex()
    ctrl_signed_head = {
        "merkle_root_sha256": root_ctrl,
        "run_id": legit_run,
        "sequence_number": 3,
        "authority_pubkey_hex": owner_ca_pub_hex,
        "signature_hex": ctrl_head_sig
    }

    assert CryptographicLedgerVerifier.verify_merkle_root_custody(
        signed_head_envelope=ctrl_signed_head,
        expected_head_root=root_ctrl,
        active_run_id=legit_run,
        host_state=legit_host_state
    ) is True


def test_control_r1_genuinely_provisioned_host_trust_admits_upper_half_candidates():
    """Control R.1: Genuinely Provisioned Host Trust Admits Upper-Half Candidates -> PASS (32 candidates, 16 admitted)."""
    owner_ca_priv = ed25519.Ed25519PrivateKey.generate()
    owner_ca_pub_hex = owner_ca_priv.public_key().public_bytes_raw().hex()
    legit_host_state = HostStateStore(trusted_authority_pubkeys={owner_ca_pub_hex}, privileged=True)

    worker_priv = ed25519.Ed25519PrivateKey.generate()
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()
    trusted_workers = {worker_pub_hex}
    active_run = "run_ctrl_r1"

    grid = [{"candidate_id": f"c_{i:02d}", "configuration_sha256": hashlib.sha256(f"cfg_{i}".encode()).hexdigest()} for i in range(32)]
    contract = make_committed_run_contract(
        active_run, grid, trusted_workers, metric_direction="MAXIMIZE",
        authority_priv=owner_ca_priv, register_in_host=True, host_state=legit_host_state
    )

    population = [
        make_signed_candidate(worker_priv, f"c_{i:02d}", active_run, metric_val=float(32 - i), cfg_hash=grid[i]["configuration_sha256"])
        for i in range(32)
    ]

    ranked = PopulationRankingVerifier.canonicalize_and_rank_population(
        population, run_contract=contract, host_state=legit_host_state
    )
    assert len(ranked) == 32

    admitted = []
    for c in ranked[:16]:
        assert PopulationRankingVerifier.admit_training_target(
            c, population=population, run_contract=contract, host_state=legit_host_state
        )
        admitted.append(c["candidate_id"])
    assert len(admitted) == 16


def test_control_r2_genuinely_provisioned_host_trust_verifies_valid_current_ledger_head():
    """Control R.2: Genuinely Provisioned Host Trust Verifies Valid Current Ledger Head -> PASS (Ledger custody verified)."""
    owner_ca_priv = ed25519.Ed25519PrivateKey.generate()
    owner_ca_pub_hex = owner_ca_priv.public_key().public_bytes_raw().hex()
    legit_host_state = HostStateStore(trusted_authority_pubkeys={owner_ca_pub_hex}, privileged=True)
    active_run = "run_ctrl_r2"

    leaf = hashlib.sha256(b"receipt_001").hexdigest()
    root = CryptographicLedgerVerifier.compute_merkle_root([leaf], enforce_rfc6962=True)
    
    legit_host_state.record_ledger_sequence(active_run, 7)
    legit_host_state.record_committed_head(active_run, root)

    head_body = {"merkle_root_sha256": root, "run_id": active_run, "sequence_number": 7}
    head_sig = owner_ca_priv.sign(canonical_json(head_body)).hex()
    signed_head = {
        "merkle_root_sha256": root,
        "run_id": active_run,
        "sequence_number": 7,
        "authority_pubkey_hex": owner_ca_pub_hex,
        "signature_hex": head_sig
    }

    assert CryptographicLedgerVerifier.verify_merkle_root_custody(
        signed_head_envelope=signed_head,
        expected_head_root=root,
        active_run_id=active_run,
        min_sequence_number=7,
        expected_sequence_number=7,
        committed_head_root=root,
        host_state=legit_host_state
    )
